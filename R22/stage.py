"""Isolated comparator based on R1.6 model.Builder.stage. Only native products and table identity differ."""

from model import NS, Builder


class Comparator(Builder):
    def stage(self, st, barrier):
        self.h = int(st.Stage)
        ends = []
        al, cast = self.a["ALULatency"], self.a["CastLatency"]
        for aa, bb in zip(st.AddressesA, st.AddressesB):
            self.bf += 1
            lock = self.put(8, barrier)
            va, vb = self.mem(1, int(aa), lock), self.mem(1, int(bb), lock)
            if self.h > 1:
                va = self.norm(st.Boundary, va)
                vb = self.norm(st.Boundary, vb)
                lock = self.last_normal_lock  # preserve actual frozen constant dependency
            zi = 2 ** (self.h - 1) + int(aa) // (2 * 2 ** (8 - self.h))
            constant = self.put(4, lock, self.a["ConstantReadLatency"])
            self.nodes[constant]["Address"] = zi - 1
            self.sem(constant, 6, context=4)
            v = self.mul([vb, constant])
            self.nodes[v].update(Source1=vb, Source2=constant)
            if self.method == "M":
                v = self.mul(v)  # x * 3327
                v = self.put(5, v, al)  # low 16
                v = self.mul(v)  # m*q
                v = self.put(5, v, 4 * al)  # add x, shift, compare, subtract
            else:
                v = self.put(5, v, 2 * al)  # low byte, high quotient
                v = self.mul(v)  # low * 13
                v = self.put(5, v, 4 * al)  # subtract high and q, low byte, high quotient
                v = self.mul(v)
                v = self.put(5, v, 3 * al)  # subtract high, compare, subtract
            v = self.put(5, v, cast + self.a["ReducerOutputLatency"])
            self.native.append(NS(Method=self.method, Domain=st.Operand.OutputDomain.copy()))
            self.sem(v, 5, vb, constant, 1, len(self.native))
            sums = self.put(5, [va, v], 2 * al)
            self.sem(sums, 3, va, v)
            oa = self.norm(st.StoreA, sums, 1)
            ob = self.norm(st.StoreB, sums, 2)
            wa, wb = self.mem(2, int(aa), oa), self.mem(2, int(bb), ob)
            ends.append(self.put(9, [wa, wb]))
        barrier = self.put(12, ends)
        self.sem(barrier, 7, context=self.h)
        return barrier
