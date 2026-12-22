#pragma once

#include <Arduino.h>
#include <Wire.h>
#include "sdp810_codec.h"

class Sdp810 {
public:
    static constexpr uint8_t address = 0x25;
    enum class Result { ok, busError, crcError, wrongScale };

    explicit Sdp810(TwoWire& bus) : bus_(bus) {}

    Result begin() {
        // A USB reset need not remove sensor power: stop before restarting.
        command(0x3ff9);
        delay(2);
        if (!command(0x3615)) return Result::busError;
        // First result at 8 ms; allow the additional 12 ms settling time.
        delay(25);
        uint8_t data[9];
        const auto result = readBytes(data, sizeof(data));
        if (result != Result::ok) return result;
        scale_ = sdp810::signedWord(data + 6);
        return scale_ == 240 ? Result::ok : Result::wrongScale;
    }

    Result read(int16_t& pressure, int16_t& temperature) {
        uint8_t data[6];
        const auto result = readBytes(data, sizeof(data));
        if (result == Result::ok) {
            pressure = sdp810::signedWord(data);
            temperature = sdp810::signedWord(data + 3);
        }
        return result;
    }

    int16_t scale() const { return scale_; }

    bool stop() {
        const bool result = command(0x3ff9);
        delay(2);
        return result;
    }

private:
    bool command(uint16_t value) {
        bus_.beginTransmission(address);
        bus_.write(uint8_t(value >> 8));
        bus_.write(uint8_t(value));
        return bus_.endTransmission() == 0;
    }

    Result readBytes(uint8_t* data, size_t size) {
        if (bus_.requestFrom(address, size) != size) {
            while (bus_.available()) bus_.read();
            return Result::busError;
        }
        for (size_t i = 0; i < size; ++i) data[i] = bus_.read();
        return sdp810::validWords(data, size) ? Result::ok : Result::crcError;
    }

    TwoWire& bus_;
    int16_t scale_ = 0;
};
