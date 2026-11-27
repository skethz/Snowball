#pragma once
#include "ami.h"
#define AMI_LOGIC_UUID_SIZE (32 + 1)
typedef struct ami_device ami_device;
extern "C" {
int ami_dev_find(const char *bdf, ami_device **dev);
void ami_dev_delete(ami_device **dev);
int ami_dev_request_access(ami_device *dev);
int ami_dev_read_uuid(ami_device *dev, char buf[AMI_LOGIC_UUID_SIZE]);
}
