# Host steps of the heuristic, used by stocks/heuristic.py.
CXXFLAGS ?= -O2 -std=c++17

libreduce.so: reduce.cpp
	$(CXX) $(CXXFLAGS) -fPIC -shared -o $@ $<

clean:
	rm -f libreduce.so

.PHONY: clean
