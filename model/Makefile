# Cycle-level model of the Snowball engine and its bit-exact check against the reference model sbw_ref.hpp.
# The paper used g++ 13.3.0 with -O3 -std=c++17 on Linux (results do not depend on the compiler or the thread count).
CXXFLAGS ?= -O3 -std=c++17
LDLIBS ?= -pthread

all: snowball_model

snowball_model: snowball_model.cpp
	$(CXX) $(CXXFLAGS) -o $@ $< $(LDLIBS)

cmp_ref: cmp_ref.cpp snowball_model.cpp sbw_ref.hpp
	$(CXX) $(CXXFLAGS) -o $@ cmp_ref.cpp $(LDLIBS)

cmp_ref_g50: cmp_ref.cpp snowball_model.cpp sbw_ref.hpp
	$(CXX) $(CXXFLAGS) -DSBW_G=50 -o $@ cmp_ref.cpp $(LDLIBS)

validate: snowball_model cmp_ref cmp_ref_g50
	./validate.sh

clean:
	rm -f snowball_model cmp_ref cmp_ref_g50

.PHONY: all validate clean
