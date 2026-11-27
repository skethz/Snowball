#pragma once
#include "ami_device.h"
extern "C" {
int ami_mem_bar_read(ami_device *dev, uint8_t idx, uint64_t offset, uint32_t *val);
int ami_mem_bar_write(ami_device *dev, uint8_t idx, uint64_t offset, uint32_t val);
int ami_mem_bar_read_range(ami_device *dev, uint8_t idx, uint64_t offset, uint32_t num, uint32_t *val);
int ami_mem_bar_write_range(ami_device *dev, uint8_t idx, uint64_t offset, uint32_t num, uint32_t *val);
}
