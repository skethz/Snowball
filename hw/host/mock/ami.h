// Test double of the AVED AMI API (only what v80_device.hpp uses); see mock_ami.cpp. Not for the board.
#pragma once
#include <cstdint>
#define AMI_STATUS_OK 0
#define AMI_STATUS_ERROR (-1)
extern "C" const char *ami_get_last_error(void);
