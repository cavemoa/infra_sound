#include <cassert>
#include <cstdio>
#include "protocol.h"

int main() {
    const uint8_t known[] = {'1','2','3','4','5','6','7','8','9'};
    assert(infr::crc32(known, sizeof(known)) == 0xcbf43926);
    infr::Block block;
    block.boot = 0x12345678;
    block.sequence = 42;
    block.startUs = 1234567890123ULL;
    block.dropped = 3;
    block.temperature = -1000;
    block.temperatureValid = true;
    for (size_t i = 0; i < infr::sampleCount; ++i) {
        block.samples[i] = int(i) - 50;
        block.offsets[i] = i * 10000;
        block.quality[i] = i == 17 ? infr::crcError : 0;
    }
    uint8_t frame[infr::frameSize + 1] = {};
    frame[infr::frameSize] = 0xa5;
    infr::encode(block, frame);
    assert(frame[infr::frameSize] == 0xa5);
    return std::fwrite(frame, 1, infr::frameSize, stdout) == infr::frameSize ? 0 : 1;
}
