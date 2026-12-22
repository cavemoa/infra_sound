#include <Arduino.h>
#include <ArduinoOTA.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <WiFi.h>
#include <Wire.h>
#include <atomic>
#include <esp_ota_ops.h>
#include <esp_random.h>
#include <esp_timer.h>
#include <freertos/event_groups.h>
#include "board_config.h"
#include "protocol.h"
#include "sdp810.h"
#include "secrets.h"

// Arduino otherwise accepts a new OTA image before our sensor self-test runs.
extern "C" bool verifyRollbackLater() { return true; }

namespace {
constexpr char firmwareVersion[] = "0.3.0";
constexpr char buildTime[] = __DATE__ " " __TIME__;
constexpr uint16_t streamPort = 9000;
constexpr EventBits_t pauseRequest = BIT0, pauseAck = BIT1, resumeRequest = BIT2;
Sdp810 sensor(Wire);
QueueHandle_t blocks = nullptr;
EventGroupHandle_t control = nullptr;
NetworkServer streamServer(streamPort, 1);
NetworkClient streamClient;
WebServer web(80);
std::atomic<bool> sensorReady{false};
std::atomic<uint32_t> goodBlocks{0}, invalidSamples{0}, lastSequence{0}, droppedBlocks{0};
bool taskStarted = false, servicesStarted = false, otaInProgress = false;
bool pendingVerification = false;
uint32_t bootId = 0, lastWifiAttempt = 0;
uint8_t frame[infr::frameSize];
size_t sent = infr::frameSize;
int transport = 0;  // 0=none, 1=USB, 2=TCP. TCP takes priority.

void sampleTask(void*) {
    constexpr TickType_t period = pdMS_TO_TICKS(board::samplePeriodMs);
    static_assert(period > 0 && period * portTICK_PERIOD_MS == 10,
                  "FreeRTOS tick must represent an exact 10 ms period");
    TickType_t wake = xTaskGetTickCount();
    uint32_t sequence = 0;
    int64_t previous = 0;
    for (;;) {
        // Pause cooperatively at a block boundary, never in a Wire transaction.
        if (xEventGroupGetBits(control) & pauseRequest) {
            sensor.stop();
            sensorReady = false;
            xEventGroupSetBits(control, pauseAck);
            xEventGroupWaitBits(control, resumeRequest, pdTRUE, pdFALSE, portMAX_DELAY);
            xEventGroupClearBits(control, pauseAck);
            wake = xTaskGetTickCount();
            previous = 0;
        }
        if (!sensorReady) {
            sensorReady = sensor.begin() == Sdp810::Result::ok;
            if (!sensorReady) {
                vTaskDelay(pdMS_TO_TICKS(100));
                continue;  // Still acknowledge OTA even with a failed sensor.
            }
            wake = xTaskGetTickCount();
            previous = 0;
        }
        infr::Block block;
        block.boot = bootId;
        block.sequence = sequence++;
        block.scale = sensor.scale();
        block.dropped = droppedBlocks.load();
        bool allGood = true;
        for (size_t i = 0; i < infr::sampleCount; ++i) {
            if (xTaskDelayUntil(&wake, period) == pdFALSE) {
                block.quality[i] |= infr::timingError;
                wake = xTaskGetTickCount();
            }
            const int64_t now = esp_timer_get_time();
            if (previous && (now - previous < 8000 || now - previous > 12000))
                block.quality[i] |= infr::timingError;
            previous = now;
            if (i == 0) block.startUs = now;
            block.offsets[i] = uint32_t(now - block.startUs);
            int16_t pressure = 0, temperature = 0;
            const auto result = sensor.read(pressure, temperature);
            if (result == Sdp810::Result::busError) block.quality[i] |= infr::busError;
            else if (result == Sdp810::Result::crcError) block.quality[i] |= infr::crcError;
            else if (result == Sdp810::Result::ok) {
                block.samples[i] = pressure;
                block.temperature = temperature;
                block.temperatureValid = true;
            }
            if (block.quality[i]) {
                ++invalidSamples;
                allGood = false;
            }
        }
        if (allGood) ++goodBlocks;
        lastSequence = block.sequence;
        if (xQueueSend(blocks, &block, 0) != pdTRUE) ++droppedBlocks;
    }
}

void sendHealth() {
    const esp_partition_t* partition = esp_ota_get_running_partition();
    esp_ota_img_states_t state = ESP_OTA_IMG_UNDEFINED;
    esp_ota_get_state_partition(partition, &state);
    char json[800];
    snprintf(json, sizeof(json),
        "{\"firmware\":\"%s\",\"build\":\"%s\",\"hostname\":\"%s\","
        "\"ip\":\"%s\",\"boot\":%lu,\"uptime_ms\":%lu,\"rssi_dbm\":%d,"
        "\"sensor_ready\":%s,\"good_blocks\":%lu,\"invalid_samples\":%lu,"
        "\"last_sequence\":%lu,\"queue_drops\":%lu,\"queue_blocks\":%u,"
        "\"free_heap\":%lu,\"stream_port\":%u,\"ota_port\":3232,"
        "\"ota_ready\":%s,\"partition\":\"%s\",\"ota_state\":%d,\"pending_verification\":%s}",
        firmwareVersion, buildTime, node_config::hostname, WiFi.localIP().toString().c_str(),
        static_cast<unsigned long>(bootId), static_cast<unsigned long>(millis()), WiFi.RSSI(),
        sensorReady ? "true" : "false", static_cast<unsigned long>(goodBlocks.load()),
        static_cast<unsigned long>(invalidSamples.load()), static_cast<unsigned long>(lastSequence.load()),
        static_cast<unsigned long>(droppedBlocks.load()), blocks ? uxQueueMessagesWaiting(blocks) : 0,
        static_cast<unsigned long>(ESP.getFreeHeap()), streamPort,
        servicesStarted && !pendingVerification ? "true" : "false", partition->label,
        static_cast<int>(state), pendingVerification ? "true" : "false");
    web.send(200, "application/json", json);
}

void configureOTA() {
    ArduinoOTA.setHostname(node_config::hostname);
    ArduinoOTA.setPassword(node_config::ota_password);
    ArduinoOTA.setTimeout(5000);
    ArduinoOTA.onPrepare([]() {
        otaInProgress = true;
        streamClient.stop();
        if (taskStarted) {
            xEventGroupClearBits(control, resumeRequest);
            xEventGroupSetBits(control, pauseRequest);
            const auto result = xEventGroupWaitBits(control, pauseAck, pdFALSE, pdFALSE, pdMS_TO_TICKS(2000));
            if (!(result & pauseAck)) ESP.restart();  // Abort before any flash update begins.
        }
        if (blocks) xQueueReset(blocks);
        sent = infr::frameSize;
        transport = 0;
    });
    ArduinoOTA.onError([](ota_error_t) {
        // Includes an interrupted upload. Leave the existing application usable.
        if (otaInProgress) {
            Update.abort();
            if (taskStarted) {
                xEventGroupClearBits(control, pauseRequest);
                xEventGroupSetBits(control, resumeRequest);
            }
            otaInProgress = false;
        }
    });
    ArduinoOTA.onEnd([]() { /* Default ArduinoOTA behavior reboots after success. */ });
}

void networkLoop() {
    if (WiFi.status() != WL_CONNECTED) {
        if (servicesStarted) {
            streamClient.stop();
            streamServer.end();
            web.stop();
            ArduinoOTA.end();
            servicesStarted = false;
        }
        if (millis() - lastWifiAttempt >= 15000) {
            lastWifiAttempt = millis();
            WiFi.reconnect();
        }
        return;
    }
    if (!servicesStarted) {
        ArduinoOTA.begin();
        MDNS.addService("infr", "tcp", streamPort);
        streamServer.begin();
        streamServer.setNoDelay(true);
        web.begin();
        servicesStarted = true;
    }
    web.handleClient();
    // Do not install a second image before the first one has passed local checks.
    if (!pendingVerification) ArduinoOTA.handle();
    if (streamServer.hasClient()) {
        NetworkClient incoming = streamServer.accept();
        if (streamClient.connected()) incoming.stop();  // One waveform consumer.
        else {
            streamClient = incoming;
            streamClient.setNoDelay(true);
            streamClient.setConnectionTimeout(100);
            sent = infr::frameSize;  // Fresh framing on each new connection.
            transport = 0;
        }
    }
}

void verifyBoot() {
    if (!pendingVerification) return;
    // Local acquisition checks do not depend on the AP or a remote server being up.
    if (sensorReady && goodBlocks >= 3) {
        if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) pendingVerification = false;
    } else if (millis() > 30000) {
        esp_ota_mark_app_invalid_rollback_and_reboot();
        ESP.restart();
    }
}
}  // namespace

void setup() {
    pinMode(board::sensorPower, OUTPUT);
    digitalWrite(board::sensorPower, HIGH);
    Serial.begin(115200);
    Serial.setTxTimeoutMs(5);
    delay(100);
    Serial.println("\n# Infrasound Wi-Fi/USB waveform v1 + local OTA, firmware 0.3.0");
    bootId = esp_random();
    esp_ota_img_states_t state;
    pendingVerification = esp_ota_get_state_partition(esp_ota_get_running_partition(), &state) == ESP_OK
        && state == ESP_OTA_IMG_PENDING_VERIFY;
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    WiFi.setHostname(node_config::hostname);
    WiFi.setSleep(false);
    WiFi.setAutoReconnect(true);
    WiFi.begin(node_config::ssid, node_config::wifi_password);
    configureOTA();
    web.on("/health", HTTP_GET, sendHealth);
    web.on("/", HTTP_GET, []() { web.send(200, "text/plain", "Infrasound node. GET /health; waveform TCP 9000; authenticated ArduinoOTA UDP 3232.\n"); });
    if (!Wire.begin(board::sda, board::scl, board::i2cHz)) return;
    Wire.setTimeOut(5);
    control = xEventGroupCreate();
    blocks = xQueueCreate(60, sizeof(infr::Block));
    if (!control || !blocks) return;
    taskStarted = xTaskCreate(sampleTask, "SensorTask", 4096, nullptr, 3, nullptr) == pdPASS;
}

void loop() {
    verifyBoot();
    networkLoop();
    if (!taskStarted || otaInProgress) {
        delay(5);
        return;
    }
    const int nextTransport = streamClient.connected() ? 2 : (Serial ? 1 : 0);
    if (nextTransport != transport) {
        // A partial frame cannot be continued on a different transport.
        sent = infr::frameSize;
        transport = nextTransport;
    }
    if (!transport) {
        delay(5);
        return;
    }
    if (sent == infr::frameSize) {
        infr::Block block;
        if (xQueueReceive(blocks, &block, 0) != pdTRUE) {
            delay(2);
            return;
        }
        infr::encode(block, frame);
        sent = 0;
    }
    if (transport == 2) sent += streamClient.write(frame + sent, infr::frameSize - sent);
    else sent += Serial.write(frame + sent, infr::frameSize - sent);
    delay(1);
}
