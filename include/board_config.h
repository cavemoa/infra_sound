#pragma once

#include <cstdint>

namespace board {
constexpr int sensorPower = 0;
constexpr int sda = 9;
constexpr int scl = 10;
constexpr uint32_t i2cHz = 400000;
constexpr uint32_t samplePeriodMs = 10;
}  // namespace board
