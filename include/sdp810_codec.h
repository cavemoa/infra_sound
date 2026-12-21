#pragma once

#include <cstddef>
#include <cstdint>

namespace sdp810 {
inline uint8_t crc8(const uint8_t* data, size_t size) {
    uint8_t crc = 0xff;
    for (size_t i = 0; i < size; ++i) {
        crc ^= data[i];
        for (unsigned bit = 0; bit < 8; ++bit) {
            crc = (crc & 0x80) ? (crc << 1) ^ 0x31 : crc << 1;
        }
    }
    return crc;
}

inline bool validWords(const uint8_t* data, size_t size) {
    if (size == 0 || size % 3 != 0) return false;
    for (size_t i = 0; i < size; i += 3) {
        if (crc8(data + i, 2) != data[i + 2]) return false;
    }
    return true;
}

inline int16_t signedWord(const uint8_t* data) {
    const uint16_t raw = (uint16_t(data[0]) << 8) | data[1];
    return raw < 0x8000 ? int16_t(raw) : int16_t(int32_t(raw) - 65536);
}
}  // namespace sdp810
