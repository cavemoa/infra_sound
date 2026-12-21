#include <cassert>
#include <cstdint>
#include <cstdio>
#include "sdp810_codec.h"

int main() {
    // Independent known-answer vector from Sensirion datasheet section 6.4.
    const uint8_t reference[] = {0xbe, 0xef, 0x92};
    assert(sdp810::crc8(reference, 2) == 0x92);
    assert(sdp810::validWords(reference, 3));
    assert(!sdp810::validWords(reference, 2));
    assert(!sdp810::validWords(reference, 0));
    // Corruption in every bit of the received word/checksum must be detected.
    for (unsigned bit = 0; bit < 24; ++bit) {
        uint8_t corrupt[] = {0xbe, 0xef, 0x92};
        corrupt[bit / 8] ^= 1u << (bit % 8);
        assert(!sdp810::validWords(corrupt, 3));
    }
    const uint8_t multiple[] = {0xbe, 0xef, 0x92, 0xbe, 0xef, 0x93};
    assert(!sdp810::validWords(multiple, 6));
    const uint8_t positive[] = {0x00, 0xf0};
    const uint8_t negative[] = {0xff, 0x10};
    const uint8_t lowest[] = {0x80, 0x00};
    const uint8_t highest[] = {0x7f, 0xff};
    assert(sdp810::signedWord(positive) == 240);
    assert(sdp810::signedWord(negative) == -240);
    assert(sdp810::signedWord(lowest) == -32768);
    assert(sdp810::signedWord(highest) == 32767);
    puts("SDP810 CRC and signed decoding checks passed");
}
