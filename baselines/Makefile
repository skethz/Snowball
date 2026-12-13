# ReAIM-family baselines of Table 2 (C++). Neal and Tabu come from pip (requirements.txt).
# The paper used g++ 13.3.0 with -O3 -std=c++17 on Linux.
CXXFLAGS ?= -O3 -std=c++17

all: reaim_mcp

reaim_mcp: reaim_mcp.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f reaim_mcp

.PHONY: all clean
