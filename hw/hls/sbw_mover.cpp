// HLS front end of the Snowball-W engine: forwards command beats from HBM to the RTL core and stores its result beats.
// Top name and bundles follow the existing V80 board flow (sca_v80, control, gmem0/gmem1).
#include <ap_int.h>
#include <hls_stream.h>
#include <ap_axi_sdata.h>
typedef ap_uint<512> Beat;
typedef ap_axiu<512, 0, 0, 0> Pkt;
extern "C" void sca_v80(const Beat *src, Beat *dst, unsigned nin, unsigned nout, hls::stream<Pkt> &to_core, hls::stream<Pkt> &from_core) {
#pragma HLS INTERFACE m_axi port=src bundle=gmem0 offset=slave depth=65536 max_read_burst_length=64 num_read_outstanding=16
#pragma HLS INTERFACE m_axi port=dst bundle=gmem1 offset=slave depth=64 max_write_burst_length=16
#pragma HLS INTERFACE s_axilite port=src bundle=control
#pragma HLS INTERFACE s_axilite port=dst bundle=control
#pragma HLS INTERFACE s_axilite port=nin bundle=control
#pragma HLS INTERFACE s_axilite port=nout bundle=control
#pragma HLS INTERFACE s_axilite port=return bundle=control
#pragma HLS INTERFACE axis port=to_core
#pragma HLS INTERFACE axis port=from_core
send:
    for (unsigned i = 0; i < nin; i++) {
#pragma HLS PIPELINE II=1
        Pkt p; p.data = src[i]; p.keep = -1; p.strb = -1; p.last = (i == nin - 1);
        to_core.write(p);
    }
recv:
    for (unsigned i = 0; i < nout; i++) {
#pragma HLS PIPELINE II=1
        dst[i] = from_core.read().data;
    }
}
