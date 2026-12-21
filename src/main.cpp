#include <Arduino.h>
#include <Wire.h>
#include <cmath>
#include <esp_timer.h>
#include "board_config.h"
#include "sdp810.h"

namespace {
Sdp810 sensor(Wire);
QueueHandle_t summaries = nullptr;
bool running = false;

struct Summary {
    uint32_t sequence = 0;
    int64_t startUs = 0;
    int64_t blockIntervalUs = 0;
    uint32_t valid = 0;
    uint32_t crcErrors = 0;
    uint32_t busErrors = 0;
    uint32_t overruns = 0;
    int64_t minIntervalUs = INT64_MAX;
    int64_t maxIntervalUs = 0;
    int16_t minimum = INT16_MAX;
    int16_t maximum = INT16_MIN;
    int16_t temperature = 0;
    int64_t sum = 0;
    int64_t sumSquares = 0;
};

void sampleTask(void*) {
    constexpr TickType_t period = pdMS_TO_TICKS(board::samplePeriodMs);
    static_assert(period > 0, "FreeRTOS tick cannot represent 10 ms");
    static_assert(1000 % configTICK_RATE_HZ == 0 &&
                  period * portTICK_PERIOD_MS == board::samplePeriodMs,
                  "FreeRTOS tick must represent an exact 10 ms period");
    TickType_t wake = xTaskGetTickCount();
    uint32_t sequence = 0;
    int64_t previousStart = 0;
    int64_t previousSample = 0;
    for (;;) {
        Summary summary;
        summary.sequence = sequence++;
        for (unsigned i = 0; i < 100; ++i) {
            if (xTaskDelayUntil(&wake, period) == pdFALSE) {
                ++summary.overruns;
                // Do not turn a missed deadline into a burst of catch-up reads.
                wake = xTaskGetTickCount();
            }
            const int64_t now = esp_timer_get_time();
            if (i == 0) {
                summary.startUs = now;
                summary.blockIntervalUs = previousStart ? now - previousStart : 0;
                previousStart = now;
            }
            if (previousSample) {
                const int64_t interval = now - previousSample;
                if (interval < summary.minIntervalUs) summary.minIntervalUs = interval;
                if (interval > summary.maxIntervalUs) summary.maxIntervalUs = interval;
            }
            previousSample = now;
            int16_t pressure = 0, temperature = 0;
            const auto result = sensor.read(pressure, temperature);
            if (result == Sdp810::Result::busError) ++summary.busErrors;
            else if (result == Sdp810::Result::crcError) ++summary.crcErrors;
            else if (result == Sdp810::Result::ok) {
                ++summary.valid;
                summary.sum += pressure;
                summary.sumSquares += int64_t(pressure) * pressure;
                if (pressure < summary.minimum) summary.minimum = pressure;
                if (pressure > summary.maximum) summary.maximum = pressure;
                summary.temperature = temperature;
            }
        }
        // Latest diagnostic only; USB backpressure must not block acquisition.
        xQueueOverwrite(summaries, &summary);
    }
}

bool scanBus() {
    bool found = false;
    Serial.printf("I2C SDA=%d SCL=%d clock=%lu Hz\n", board::sda, board::scl,
                  static_cast<unsigned long>(board::i2cHz));
    for (uint8_t address = 0x08; address <= 0x77; ++address) {
        Wire.beginTransmission(address);
        if (Wire.endTransmission() == 0) {
            Serial.printf("I2C found 0x%02X%s\n", address,
                          address == 0x18 ? " (MCP9808 candidate; driver pending)" : "");
            if (address == Sdp810::address) found = true;
        }
    }
    return found;
}
}  // namespace

void setup() {
    // Keep power steady; blinking the sensor rail would invalidate readings.
    pinMode(board::sensorPower, OUTPUT);
    digitalWrite(board::sensorPower, HIGH);
    Serial.begin(115200);
    const uint32_t waitStart = millis();
    while (!Serial && millis() - waitStart < 3000) delay(10);
    delay(100);
    Serial.println("\nINFR bench bring-up v0.1 (USB only; no UTC/network/OTA)");
    Serial.printf("Chip=%s revision=%u cores=%u CPU=%lu MHz flash=%lu bytes\n",
                  ESP.getChipModel(), ESP.getChipRevision(), ESP.getChipCores(),
                  static_cast<unsigned long>(ESP.getCpuFreqMHz()),
                  static_cast<unsigned long>(ESP.getFlashChipSize()));
    if (!Wire.begin(board::sda, board::scl, board::i2cHz)) {
        Serial.println("ERROR: cannot initialize I2C");
        return;
    }
    Wire.setTimeOut(5);
    if (!scanBus()) {
        Serial.println("ERROR: SDP810 absent at 0x25; check wiring/power/pull-ups, then reset");
        return;
    }
    const auto result = sensor.begin();
    if (result != Sdp810::Result::ok) {
        Serial.printf("ERROR: SDP810 init result=%d scale=%d (0=ok 1=bus 2=CRC 3=scale)\n",
                      static_cast<int>(result), sensor.scale());
        return;
    }
    Serial.printf("SDP810 ready: scale=%d counts/Pa; command=0x3615; polling=100 Hz\n",
                  sensor.scale());
    Serial.println("seq,start_us,block_dt_us,valid,crc_errors,bus_errors,overruns,min_dt_us,max_dt_us,mean_pa,min_pa,max_pa,stddev_pa,sdp_temp_c");
    summaries = xQueueCreate(1, sizeof(Summary));
    if (!summaries) {
        Serial.println("ERROR: cannot allocate summary queue");
        return;
    }
    running = xTaskCreate(sampleTask, "SensorTask", 4096, nullptr, 3, nullptr) == pdPASS;
    if (!running) Serial.println("ERROR: cannot create SensorTask");
}

void loop() {
    if (!running) {
        Serial.println("Acquisition stopped; inspect startup errors and reset after correction.");
        delay(5000);
        return;
    }
    Summary summary;
    if (xQueueReceive(summaries, &summary, pdMS_TO_TICKS(1500)) != pdTRUE) {
        Serial.println("ERROR: sensor task produced no summary");
        return;
    }
    const double mean = summary.valid ? double(summary.sum) / summary.valid : NAN;
    const double variance = summary.valid ?
        fmax(0.0, double(summary.sumSquares) / summary.valid - mean * mean) : NAN;
    Serial.printf("%lu,%lld,%lld,%lu,%lu,%lu,%lu,%lld,%lld,%.6f,%.6f,%.6f,%.6f,%.3f\n",
                  static_cast<unsigned long>(summary.sequence), summary.startUs,
                  summary.blockIntervalUs, static_cast<unsigned long>(summary.valid),
                  static_cast<unsigned long>(summary.crcErrors),
                  static_cast<unsigned long>(summary.busErrors),
                  static_cast<unsigned long>(summary.overruns),
                  summary.minIntervalUs, summary.maxIntervalUs, mean / sensor.scale(),
                  summary.valid ? double(summary.minimum) / sensor.scale() : NAN,
                  summary.valid ? double(summary.maximum) / sensor.scale() : NAN,
                  sqrt(variance) / sensor.scale(),
                  summary.valid ? summary.temperature / 200.0 : NAN);
}
