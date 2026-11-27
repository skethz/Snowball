// Prints the logic UUID of the image resident on the V80 as one JSON line; reads only, writes nothing to the card.
// usage: probe_uuid [BDF]   (default 01:00.0)
#include <ami.h>
#include <ami_device.h>
#include <cctype>
#include <cstdio>
#include <string>
int main(int argc, char **argv) {
    const char *bdf = argc > 1 ? argv[1] : "01:00.0";
    ami_device *h = nullptr;
    if (ami_dev_find(bdf, &h) != AMI_STATUS_OK) { fprintf(stderr, "ERROR: find %s: %s\n", bdf, ami_get_last_error()); return 1; }
    char v[AMI_LOGIC_UUID_SIZE] = {};
    const int rc = ami_dev_read_uuid(h, v);
    ami_dev_delete(&h);
    if (rc != AMI_STATUS_OK) { fprintf(stderr, "ERROR: read UUID: %s\n", ami_get_last_error()); return 1; }
    std::string u(v);
    while (!u.empty() && std::isspace((unsigned char)u.back())) u.pop_back();
    printf("{\"logic_uuid\":\"%s\",\"hardware_writes\":false}\n", u.c_str());
    return 0;
}
