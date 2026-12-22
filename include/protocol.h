#pragma once

#include <cstddef>
#include <cstdint>

namespace infr {
constexpr size_t sampleCount = 100;
constexpr size_t frameSize = 744;
constexpr uint8_t crcError = 1;
constexpr uint8_t busError = 2;
constexpr uint8_t timingError = 4;

struct Block {
    uint32_t boot = 0;
    uint32_t sequence = 0;
    uint64_t startUs = 0;
    uint32_t dropped = 0;
    uint16_t scale = 240;
    int16_t temperature = 0;
    bool temperatureValid = false;
    int16_t samples[sampleCount] = {};
    uint32_t offsets[sampleCount] = {};
    uint8_t quality[sampleCount] = {};
};

inline uint32_t crc32(const uint8_t* bytes, size_t size) {
    uint32_t crc = 0xffffffff;
    for (size_t i = 0; i < size; ++i) {
        crc ^= bytes[i];
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    }
    return crc ^ 0xffffffff;
}

inline void put(uint8_t*& out, uint64_t value, unsigned bytes) {
    for (unsigned i = 0; i < bytes; ++i) *out++ = uint8_t(value >> (i * 8));
}

// Explicit little-endian encoding; never transmit the C++ struct's padding.
inline void encode(const Block& block, uint8_t* output) {
    uint8_t* p = output;
    *p++ = 'I'; *p++ = 'N'; *p++ = 'F'; *p++ = 'R';
    put(p, 1, 1);
    put(p, block.temperatureValid ? 1 : 0, 1);
    put(p, frameSize, 2);
    put(p, block.boot, 4);
    put(p, block.sequence, 4);
    put(p, block.startUs, 8);
    put(p, 10000, 4);
    put(p, block.scale, 2);
    put(p, uint16_t(block.temperature), 2);
    put(p, sampleCount, 2);
    put(p, 0, 2);
    put(p, block.dropped, 4);
    for (size_t i = 0; i < sampleCount; ++i) {
        put(p, uint16_t(block.samples[i]), 2);
        put(p, block.offsets[i], 4);
        put(p, block.quality[i], 1);
    }
    put(p, crc32(output, frameSize - 4), 4);
}
}  // namespace infr
