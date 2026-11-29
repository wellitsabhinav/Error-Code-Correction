"""Match settled Method B VCD signals to the routed netlist and SPEF."""

from collections import Counter, defaultdict, deque
from functools import lru_cache
import gzip
import math
import re

from evidence import PERIOD_PS, SIDES, parity, sequence
from liberty import evaluate, expression, leakage_value

HALF_V_SQUARED = 0.5 * 1.8**2
REGISTER_OPERAND = re.compile(r"(enc_q|rx_q)\[(\d+)\]\$")
BINS = ("AA", "AI", "IA", "II")


def net_name(raw):
    return raw.strip().lstrip("\\").replace("\\[", "[").replace("\\]", "]").replace("\\.", ".")


def spef_wire_pf(path):
    aliases, caps = {}, {}
    for line in path.read_text(encoding="ascii").splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "*C_UNIT":
            scale = float(fields[1]) * {"PF": 1, "FF": 0.001}[fields[2]]
        elif fields[0] == "*DESIGN_FLOW" and '"PIN_CAP NONE"' not in line:
            raise ValueError("SPEF must exclude cell pin loads")
        elif re.fullmatch(r"\*\d+", fields[0]) and len(fields) == 2:
            aliases[fields[0]] = fields[1]
        elif fields[0] == "*D_NET":
            name = net_name(aliases.get(fields[1], fields[1]))
            if name in caps:
                raise ValueError(f"Duplicate SPEF net: {name}")
            caps[name] = float(fields[2]) * scale
    return caps


class Routed:
    def __init__(self, files, library):
        self.library = library
        self.cells, self.driver, self.users = {}, {}, defaultdict(set)
        self.operand = {side: {} for side in SIDES}
        inputs, loads = defaultdict(set), defaultdict(float)
        contents = files["6_final.v"].read_text(encoding="ascii")
        for cell_type, instance, body in re.findall(
                r"(?ms)^[ \t]*(sky130_fd_sc_hd__\w+)\s+(\S+)\s+\((.*?)\);", contents):
            instance = net_name(instance)
            cell = library["cells"][cell_type]
            ports = {pin: net_name(net) for pin, net in re.findall(r"\.(\w+)\(([^)]+)\)", body)}
            self.cells[instance] = (cell_type, ports)
            for pin, net in ports.items():
                info = cell["pins"][pin]
                if info["direction"] == "output":
                    if net in self.driver:
                        raise ValueError(f"Multiple drivers: {net}")
                    self.driver[net] = (instance, pin)
                elif info["direction"] == "input":
                    inputs[instance].add(net)
                    self.users[net].add(instance)
                    if info["cap_pf"] is not None:
                        loads[net] += info["cap_pf"]
            operand = REGISTER_OPERAND.match(instance)
            if operand:
                self.operand[SIDES[operand[1] == "rx_q"]][int(operand[2])] = ports["Q"]
        if any(set(self.operand[side]) != set(range(width)) for side, width in zip(SIDES, (64, 72))):
            raise ValueError("Missing Phase III input-register identities in routed netlist")
        self.inputs = inputs
        self.wire_pf = spef_wire_pf(files["6_final.spef"])
        self.cap_pf = {net: self.wire_pf.get(net, 0) + loads[net] for net in self.driver}

    @lru_cache(maxsize=None)
    def cell(self, instance):
        cell_type, ports = self.cells[instance]
        return self.library["cells"][cell_type], ports

    def ancestors(self, roots):
        remaining, seen = list(roots), set()
        while remaining:
            net = remaining.pop()
            if net in seen or net not in self.driver:
                continue
            instance, _ = self.driver[net]
            if self.cell(instance)[0]["sequential"]:
                continue
            seen.add(net)
            remaining.extend(self.inputs[instance])
        return seen

    def downstream(self, roots, allow_first_register=False):
        delay = dict.fromkeys(roots, 0)
        work = deque(delay)
        while work:
            net = work.popleft()
            for instance in self.users[net]:
                cell, ports = self.cell(instance)
                if cell["sequential"] and (not allow_first_register or delay[net] != 0 or net != ports.get("D")):
                    continue
                increment = int(cell["sequential"])
                for pin, out in ports.items():
                    if cell["pins"][pin]["direction"] == "output" and out not in delay:
                        delay[out] = delay[net] + increment
                        work.append(out)
        return delay

    def affine_parity(self, side, output_masks):
        seeds = {net: (1 << bit, 0) for bit, net in self.operand[side].items()} | {"rst_ni": (0, 1)}

        @lru_cache(maxsize=None)
        def affine(net):
            if net in seeds:
                return seeds[net]
            if net not in self.driver:
                return None
            instance, pin = self.driver[net]
            cell, ports = self.cell(instance)
            if cell["sequential"]:
                return None
            names = tuple(name for name in ports if cell["pins"][name]["direction"] == "input")
            coeffs = [affine(ports[name]) for name in names]
            if any(value is None for value in coeffs):
                return None
            fn = expression(cell["pins"][pin]["function"])
            orig = tuple(offset for _, offset in coeffs)
            f_zero = evaluate(fn, dict(zip(names, orig)))
            columns = [tuple(mask >> i & 1 for mask, _ in coeffs) for i in range(len(self.operand[side]))]
            span = {orig: f_zero}
            coef = 0
            for i, column in enumerate(columns):
                basis = tuple(a ^ b for a, b in zip(orig, column))
                change = f_zero ^ evaluate(fn, dict(zip(names, basis)))
                coef |= change << i
                for state, value in tuple(span.items()):
                    target = tuple(a ^ b for a, b in zip(state, column))
                    if span.setdefault(target, value ^ change) != (value ^ change):
                        return None
            if any(evaluate(fn, dict(zip(names, state))) != value for state, value in span.items()):
                return None
            return coef, f_zero

        accessible = self.downstream(seeds.keys() - {"rst_ni"})
        linear = {net: form for net in accessible if net not in seeds and
                  (form := affine(net)) is not None and form[0].bit_count() > 1}
        roots = {net for net, (coef, _) in linear.items() if coef in output_masks}
        if {linear[n][0] for n in roots} != set(output_masks):
            raise ValueError(f"Cannot match all mapped {side} parity roots to the RTL")
        return {net: linear[net] for net in sorted(self.ancestors(roots) & linear.keys())}

    def cones(self, linear):
        capture = {}
        for side, prefix in zip(SIDES, ("enc_q", "rx_q")):
            destinations = [self.cell(name)[1]["D"] for name in self.cells if name.startswith(prefix + "[")]
            capture[side] = self.ancestors(destinations)
        before_data_out = [self.cell(name)[1]["D"] for name in self.cells if name.startswith(
            ("dec_data_o[", "dec_detected_o$", "dec_corrected_o$", "dec_uncorrectable_o$"))]
        correction = self.ancestors(before_data_out)
        clock = self.downstream(("clk_i",))
        categories = {}
        for net, (instance, _) in self.driver.items():
            if net in clock:
                categories[net] = ("clock", "global", 0)
            elif self.cell(instance)[0]["sequential"]:
                categories[net] = ("sequential", "global", 0)
            elif net in linear["encoder"]:
                categories[net] = ("encoder_parity", "encoder", 0)
            elif net in linear["decoder"]:
                categories[net] = ("decoder_syndrome", "decoder", 0)
            elif net in capture["encoder"] | capture["decoder"]:
                side = ("global" if net in capture["encoder"] & capture["decoder"] else
                        "encoder" if net in capture["encoder"] else "decoder")
                categories[net] = ("input_isolation_and_reset", side, 0)
            elif net in correction:
                categories[net] = ("correction_and_status", "decoder", 0)
            else:
                categories[net] = ("other", "global", 0)
        for side in SIDES:
            for net, stage in self.downstream(self.operand[side].values(), allow_first_register=True).items():
                group, _, _ = categories[net]
                categories[net] = (group, side, stage)
        return categories

    def standby(self, side):
        """Construct the leakage proxy for the reused D1 downstream combinational cells."""
        roots = self.operand[side]
        outputs = self.downstream(roots.values()).keys() - roots.values()
        charged_instances = {self.driver[net][0] for net in outputs}
        names = {net: bit for bit, net in roots.items()}
        plan = []
        available = set(names) | {"rst_ni"}

        def add(net):
            if net in available:
                return
            instance, pin = self.driver[net]
            cell, ports = self.cell(instance)
            if cell["sequential"]:
                raise ValueError(f"Standby proxy depends on unrelated sequential state: {net}")
            input_ports = tuple(name for name in ports if cell["pins"][name]["direction"] == "input")
            connections = tuple(ports[name] for name in input_ports)
            for source in connections:
                add(source)
            scale = self.library["units"]["watts_per_unit"]
            power = instance in charged_instances
            fn = expression(cell["pins"][pin]["function"])
            table = []
            for index in range(1 << len(input_ports)):
                values = {name: index >> i & 1 for i, name in enumerate(input_ports)}
                table.append((evaluate(fn, values), leakage_value(cell, values, scale) if power else 0))
            plan.append((net, connections, tuple(table)))
            available.add(net)
            charged_instances.discard(instance)

        count = len(charged_instances)
        for name in sorted(outputs):
            add(name)

        def state(clamp):
            nets = {name: clamp >> bit & 1 for name, bit in names.items()} | {"rst_ni": 1}
            values = []
            for out, connections, table in plan:
                index = sum(nets[source] << i for i, source in enumerate(connections))
                nets[out], leakage = table[index]
                values.append(leakage)
            return nets, math.fsum(values)

        return state, count, outputs


def vcd_steps(path, duration, tracked):
    """Yield top-level settled values at each timestamp, with VCD buses expanded."""
    with gzip.open(path, "rt", encoding="ascii") as stream:
        scope, aliases = [], defaultdict(list)
        timescale = ""
        for line in stream:
            fields = line.split()
            if not fields:
                continue
            timescale += line if len(timescale) < 300 else ""
            if fields[0] == "$scope":
                scope.append(fields[2])
            elif fields[0] == "$upscope":
                scope.pop()
            elif fields[0] == "$var" and scope == ["p3_gate_tb", "dut"]:
                width, code, name = int(fields[2]), fields[3], net_name(fields[4])
                names = [name] if width == 1 else [f"{name}[{i}]" for i in range(width)]
                if width != 1 and fields[5] != f"[{width - 1}:0]":
                    raise ValueError("Unexpected VCD bus ordering")
                aliases[code].extend((bit, n) for bit, n in enumerate(names) if n in tracked)
            elif fields[0] == "$enddefinitions":
                break
        if not re.search(r"\$timescale\s+1\s*ps\s+\$end", timescale):
            raise ValueError("Method B VCD must use 1 ps timestamps")
        present = {name for nets in aliases.values() for _, name in nets}
        if tracked - present:
            raise ValueError(f"VCD variables missing for {len(tracked - present)} nets: {sorted(tracked - present)[:6]}")
        now, changes = 0, {}
        for line in stream:
            line = line.strip()
            if not line or line[0] == "$":
                continue
            if line[0] == "#":
                after = int(line[1:])
                if after > now:
                    yield now, changes
                    now, changes = after, {}
                if now >= duration:
                    break
                continue
            if line[0] in "bB":
                value, code = line[1:].split()
            else:
                value, code = line[0], line[1:]
            if code in aliases and aliases[code]:
                number = int(value, 2)
                for bit, net in aliases[code]:
                    changes[net] = number >> bit & 1
        if now != duration:
            raise ValueError("Archived VCD duration disagrees with its receipt")


def switching(routed, linear, path, duration, trace, isolated, standby=None):
    groups = routed.cones(linear)
    steps = {side: sequence(trace, side) for side in SIDES}
    stats = defaultdict(Counter)
    values = {}
    samples = 0
    coded = {side: {net: (coef, inv) for net, (coef, inv) in nets.items()}
             for side, nets in linear.items()}
    for now, changes in vcd_steps(path, duration, set(groups)):
        cycle = now // PERIOD_PS
        for net, value in changes.items():
            before = values.get(net)
            if before is not None and before != value:
                group, side, stage = groups[net]
                key = "all"
                if side in steps:
                    index = max(0, cycle - stage)
                    a, b = (row[0] for row in steps[side][index:index + 2])
                    key = BINS[2 * (not a) + (not b)]
                stats[group, side, key]["logic_edges"] += 1
                stats[group, side, key]["pf_edges"] += routed.cap_pf[net]
                stats[group, side, key]["wire_pf_edges"] += routed.wire_pf.get(net, 0.0)
            values[net] = value
        if now % PERIOD_PS != PERIOD_PS // 2:
            continue
        samples += 1
        for side, nets in routed.operand.items():
            enable, operand = steps[side][cycle + 1]
            if isolated and not enable:
                operand = 0
            observed = sum(values[net] << i for i, net in nets.items())
            if observed != operand or any(values[net] != (parity(coef, operand) ^ inv)
                                          for net, (coef, inv) in coded[side].items()):
                raise ValueError(f"Routed logic disagrees with {side} source/VCD at cycle {cycle}")
    if samples != len(trace) + 4:
        raise ValueError("Routed VCD positive-edge sample count disagrees")
    if standby is not None:
        model, _, nets = standby
        expected, _ = model(0)
        if any(values[net] != expected[net] for net in nets):
            raise ValueError("D1 settled zero-clamp state disagrees with the standby evaluator")
    return stats
