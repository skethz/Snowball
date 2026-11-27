// The RTL core is verified separately (rtl/tb.v against sbw_ref.hpp); this only checks the mover's forwarding.
#include <ap_int.h>
#include <hls_stream.h>
#include <ap_axi_sdata.h>
#include <cstdio>
typedef ap_uint<512> Beat; typedef ap_axiu<512, 0, 0, 0> Pkt;
extern "C" void sca_v80(const Beat *src, Beat *dst, unsigned nin, unsigned nout, hls::stream<Pkt> &to_core, hls::stream<Pkt> &from_core);
int main() {
    static Beat in[65536], out[64]; hls::stream<Pkt> a, b; int bad = 0;
    for (int i = 0; i < 200; i++) { in[i] = 0; in[i](31, 0) = i * 2654435761u; in[i](511, 480) = ~i; }
    for (int i = 0; i < 5; i++) { Pkt p; p.data = 0; p.data(63, 0) = 1000 + i; p.keep = -1; p.strb = -1; p.last = 0; b.write(p); }
    sca_v80(in, out, 200, 5, a, b);
    for (int i = 0; i < 200; i++) { Pkt p = a.read(); if (p.data != in[i]) bad++; }
    for (int i = 0; i < 5; i++) if (out[i](63, 0) != 1000 + i) bad++;
    printf(bad ? "FAIL\n" : "PASS\n"); return bad != 0;
}
