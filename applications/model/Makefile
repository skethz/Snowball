# Cycle-level model of the two configurations: command-line program, batch library libsbm.so (C ABI over the same model, used by
# common/engine.py) and the bit-exact check against the reference model ../../model/sbw_ref.hpp.
# Results do not depend on the compiler or the thread count.
CXXFLAGS ?= -O3 -std=c++17
LDLIBS ?= -pthread
REF = ../../model

all: snowball_model libsbm.so

snowball_model: snowball_model.cpp
	$(CXX) $(CXXFLAGS) -o $@ $< $(LDLIBS)

libsbm.so: sbm_lib.cpp snowball_model.cpp
	$(CXX) $(CXXFLAGS) -fPIC -shared -o $@ sbm_lib.cpp $(LDLIBS)

# cmp_ref.cpp includes "snowball_model.cpp"; reading it from standard input takes this folder's model, not the one beside it
cmp_ref: $(REF)/cmp_ref.cpp snowball_model.cpp $(REF)/sbw_ref.hpp
	$(CXX) $(CXXFLAGS) -I. -I$(REF) -x c++ -o $@ - $(LDLIBS) < $(REF)/cmp_ref.cpp

cmp_ref_g50: $(REF)/cmp_ref.cpp snowball_model.cpp $(REF)/sbw_ref.hpp
	$(CXX) $(CXXFLAGS) -DSBW_G=50 -I. -I$(REF) -x c++ -o $@ - $(LDLIBS) < $(REF)/cmp_ref.cpp

validate: snowball_model cmp_ref cmp_ref_g50
	bash validate.sh

clean:
	rm -f snowball_model cmp_ref cmp_ref_g50 libsbm.so

.PHONY: all validate clean
