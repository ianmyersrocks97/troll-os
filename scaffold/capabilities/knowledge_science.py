"""Small, inspectable educational simulations. No hardware control, live forecasts or certified designs."""
from __future__ import annotations

from fractions import Fraction
import math
import random
import statistics

from .core import Blocked
from .knowledge_base import evidence, family, fingerprint, fixture
from .office_tools_utilities import image, number, save_image
from .productivity_base import digest, entries, integer, key, read, records, require, source, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_EDU = "Educational model only. "

SPECS = {
    441: ("differentiate a polynomial|integrate a polynomial", "Exact rational coefficients for univariate polynomials up to degree 16. No arbitrary expression evaluation."),
    442: ("solve a numeric equation|optimize a quadratic", "Bisection on a bracketed real polynomial root or minimization of a bounded convex quadratic."),
    443: ("run a Monte Carlo simulation|estimate a sample mean", "Seeded uniform samples and their mean or second moment. Reports an approximate normal interval."),
    444: ("simulate an ordinary differential equation|model exponential decay", _EDU + "First-order linear decay, RK4, analytic reference and half-step check."),
    445: ("simulate a rigid body|simulate a pendulum", _EDU + "A single uniform rigid rod pivoting without damping. No collisions or control outputs."),
    446: ("run a finite element example|analyze an axial bar", _EDU + "One-dimensional elastic bar with uniform elements under an end load. No structural certification."),
    447: ("simulate channel flow|model fluid flow", _EDU + "One-dimensional fully developed laminar channel profile with no-slip walls. No general CFD."),
    448: ("simulate an RC circuit|plot capacitor charging", _EDU + "Ideal low-voltage resistor and capacitor step response. No hardware connection."),
    449: ("lay out a test board|design a PCB coupon", _EDU + "Single isolated copper continuity coupon. Exports layout, local Gerber layer and BOM only. Requires engineering review."),
    450: ("analyze a frequency spectrum|find a signal peak", _EDU + "Real-valued samples, FFT peaks and declared-bandwidth check. No live sensor capture."),
    451: ("simulate a quantum gate|simulate a Bell pair", _EDU + "One-qubit rotation or fixed two-qubit Bell demonstration only."),
    452: ("view a small molecule|draw a water molecule", "Static diagram of water or carbon dioxide only. No ligand input, docking or molecular design."),
    453: ("summarize sequence archive metadata|review sequence collection sizes", "Aggregate record lengths and completeness of a supplied non-identifying inventory only. No sequences, biological analysis or alignment."),
    454: ("model a temperature grid|simulate a weather grid", _EDU + "Periodic conservative heat diffusion on a small idealized grid. No weather prediction."),
    455: ("measure a star image|locate a bright star", _EDU + "One isolated point source in a PNG with a supplied linear sky scale. No calibration service."),
    456: ("check simulation limits|compare simulation results", "Explicit intervals in matching units only. Reports numerical findings for review."),
    457: ("make an engineering test matrix|plan requirement coverage", "Boundary test cases for supplied numeric requirements. No hardware test execution."),
    458: ("compare design alternatives|score design tradeoffs", "Weighted, normalized objectives with explicit directions and admissibility intervals. Human decision required."),
    459: ("run a reproducible experiment|repeat an experiment", _EDU + "Hash-bound seeded uniform moment experiment with a second independent run. No official preregistration claim."),
    460: ("simulate coupled physical systems|model electrothermal coupling", _EDU + "Low-power lumped resistor and thermal mass. Fixed inputs and linear resistance coefficient. No design certification."),
}


def _coefficients(d, maximum=17):
    return [integer(x, -10000, 10000) for x in entries(d["coefficients"], maximum)]


def _poly(values, x):
    result = 0
    for coefficient in reversed(values):
        result = result*x + coefficient
    return result


def _symbolic(d):
    coefficients = _coefficients(d)
    op = d["operation"]
    require(op in ("differentiate", "integrate"))
    result = ([str(v*i) for i,v in enumerate(coefficients) if i] or ["0"]) if op == "differentiate" else (
        ["0"] + [str(Fraction(v,i+1)) for i,v in enumerate(coefficients)])
    return {"coefficient_order": "constant first", "operation": op, "coefficients": result,
            "integration_constant": "arbitrary" if op == "integrate" else None}


def _numeric(d):
    values = _coefficients(d, 9)
    low, high = number(d["low"], -100, 100), number(d["high"], -100, 100)
    require(low < high)
    if d["operation"] == "minimum":
        require(len(values) == 3 and values[2] > 0)
        result = min(high, max(low, -values[1]/(2*values[2])))
    else:
        require(d["operation"] == "root")
        left, right = _poly(values, low), _poly(values, high)
        require(left*right <= 0 and any(values[1:]), "Choose opposite signs or an endpoint root.")
        result = low if left == 0 else high
        if left and right:
            for _ in range(80):
                result = (low+high)/2
                test = _poly(values, result)
                if abs(test) < 1e-12:
                    break
                if test*left < 0:
                    high = result
                else:
                    low, left = result, test
        require(abs(_poly(values,result)) <= 1e-7, "Root residual exceeds the tolerance.")
    return {"x": result, "value": _poly(values,result), "operation": d["operation"]}


def _monte(d):
    low, high = number(d["low"], -100, 100), number(d["high"], -100, 100)
    require(low < high)
    seed, count = integer(d["seed"], 0, 2**31-1), integer(d["count"], 100, 50000)
    order = integer(d["moment"], 1, 2)
    rng = random.Random(seed)
    sample = [rng.uniform(low,high)**order for _ in range(count)]
    mean, se = statistics.fmean(sample), statistics.stdev(sample)/math.sqrt(count)
    exact = (low+high)/2 if order == 1 else (low*low + low*high + high*high)/3
    return {"seed": seed, "count": count, "analytic": exact, "estimate": mean, "standard_error": se,
            "approximate_95_interval": [mean - 1.96*se, mean + 1.96*se]}


def _ode(d):
    k = number(d["rate"], .001, 5)
    duration = number(d["duration"], .01, 10)
    steps = integer(d["steps"], 4, 500)
    initial = number(d["initial"], .01, 1e5)
    require(k*duration/steps <= .5, "Choose a finer integration step.")

    def trajectory(count):
        h = duration/count
        value = initial
        rows = []
        for i in range(count+1):
            rows.append([h*i,value])
            a = -k*value
            b = -k*(value+h*a/2)
            c = -k*(value+h*b/2)
            e = -k*(value+h*c)
            value += h*(a+2*b+2*c+e)/6
        return rows

    coarse, fine = trajectory(steps), trajectory(2*steps)
    exact = initial*math.exp(-k*duration)
    return {"trajectory": coarse, "reference_end": exact, "absolute_error": abs(coarse[-1][1]-exact),
            "half_step_error": abs(fine[-1][1]-exact)}


def _pendulum(d):
    length, mass = number(d["length_m"], .1, 4), number(d["mass_kg"], .01, 2)
    theta, omega = math.radians(number(d["angle_degrees"], -85, 85)), 0.
    duration = number(d["seconds"], .1, 8)
    count = integer(d["steps"], 10, 2000)
    h, factor = duration/count, 3*9.81/(2*length)
    require(h*math.sqrt(factor) <= .08, "Increase the number of integration steps.")
    points, energies = [], []
    for i in range(count+1):
        points.append([i*h, length*math.sin(theta), -length*math.cos(theta)])
        energy = mass*length*length*omega**2/6 + mass*9.81*length*(1-math.cos(theta))/2
        energies.append(energy)
        omega -= h*factor*math.sin(theta)/2
        theta += h*omega
        omega -= h*factor*math.sin(theta)/2
    return {"positions_seconds_xy_m": points, "initial_joules": energies[0],
            "max_energy_error": max(abs(e-energies[0]) for e in energies)}


def _bar(d):
    import numpy as np
    length, area = number(d["length_m"], .01, 2), number(d["area_m2"], .0001, 1)
    modulus, force = number(d["modulus_pa"], 1e5, 1e11), number(d["force_n"], .01, 50)
    count = integer(d["elements"], 2, 32)
    require(force/(area*modulus) <= .01, "Use the small-strain example range.")

    def solve(n):
        stiffness = area*modulus*n/length
        K = np.zeros((n+1,n+1))
        for i in range(n):
            K[i:i+2,i:i+2] += stiffness*np.array([[1.,-1.],[-1.,1.]])
        loads = np.zeros(n+1)
        loads[-1] = force
        displacements = np.r_[0., np.linalg.solve(K[1:,1:], loads[1:])]
        reaction = float((K@displacements-loads)[0])
        return displacements.tolist(), reaction

    coarse, reaction = solve(count)
    fine, _ = solve(2*count)
    return {"displacement_m": coarse, "reaction_n": reaction, "predicted_tip_m": force*length/(modulus*area),
            "refined_tip_m": fine[-1], "certified": False}


def _channel(d):
    from scipy.linalg import solve_banded
    import numpy as np
    h, mu = number(d["gap_m"], .0001, .1), number(d["viscosity_pa_s"], .01, 100)
    gradient, count = number(d["gradient_pa_m"], .01, 10), integer(d["intervals"], 4, 120)

    def solve(n):
        step = h/n
        bands = np.zeros((3,n-1))
        bands[0,1:] = bands[2,:-1] = -1.
        bands[1,:] = 2.
        values = solve_banded((1,1), bands, np.full(n-1, gradient*step**2/mu)).tolist()
        return [0.,*values,0.], sum(values)*step
    profile, flux = solve(count)
    _, fine_flux = solve(2*count)
    return {"velocity_m_s": profile, "flux_per_width": flux, "refined_flux": fine_flux,
            "analytic_flux": gradient*h**3/(12*mu), "wall_speed": 0.}


def _circuit(d):
    resistance = number(d["ohms"], 100, 1e6)
    capacitance = number(d["microfarads"], .01, 1000)*1e-6
    v = number(d["volts"], .01, 5)
    tau = resistance*capacitance
    wave = [[i*tau/20, v*(1-math.exp(-i/20)), v*math.exp(-i/20)/resistance] for i in range(101)]
    return {"tau_s": tau, "columns": ["time_s","capacitor_v","current_a"], "waveform": wave}


def _coupon(d):
    if d.get("fabricate") or d.get("hardware"):
        raise Blocked("Export the passive teaching diagram for engineering review only.")
    length = integer(d["spacing_mm"], 5, 50)
    clearance = number(d["edge_clearance_mm"], 1, 4)
    width = number(d["trace_mm"], .25, 1)
    require(width*1000 == round(width*1000), "Specify a trace width in whole micrometers.")
    x1, x2 = 5, length+5
    gerber = ("G04 PASSIVE TEST COUPON - COPPER ONLY*\n%FSLAX36Y36*%\n%MOMM*%\n%LPD*%\n"
              f"%ADD10C,2.000*%\n%ADD11C,{width:.3f}*%\nD10*\n"
              f"X{x1*1000000}Y5000000D03*\nX{x2*1000000}Y5000000D03*\n"
              f"D11*\nG01*\nX{x1*1000000}Y5000000D02*\nX{x2*1000000}Y5000000D01*\nM02*\n")
    layout = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {length+10} 10">'
              f'<title>Passive continuity coupon, millimetres</title><rect width="100%" height="100%" fill="#094037"/>'
              f'<path d="M5 5 H{x2}" stroke="#e8a34b" stroke-width="{width}"/>'
              f'<circle cx="5" cy="5" r="1" fill="#e8a34b"/><circle cx="{x2}" cy="5" r="1" fill="#e8a34b"/></svg>')
    return {"net": "continuity", "test_points": [[x1,5],[x2,5]], "required_clearance_mm": clearance,
            "actual_edge_clearance_mm": 4, "trace_mm": width, "requires_review": True,
            "bom": [{"kind": "integrated copper test pad", "quantity": 2}]}, {
        "coupon.svg": layout, "copper.gbr": gerber, "bom.csv": "feature,quantity\ncopper test pad,2\n"}


def _spectrum(d):
    import numpy as np
    rate = integer(d["sample_rate"], 4, 200000)
    bandwidth = number(d["declared_bandwidth_hz"], .001, rate)
    require(bandwidth < rate/2, "The declared signal reaches or exceeds Nyquist.")
    values = [number(v,-1e6,1e6) for v in entries(d["samples"], 4096)]
    require(len(values) >= 16 and len(set(values)) > 1)
    samples = np.array(values) - statistics.fmean(values)
    power = np.abs(np.fft.rfft(samples))**2 / len(samples)**2
    power[1:(-1 if len(samples)%2 == 0 else None)] *= 2
    dominant = int(np.argmax(power))
    return {"dominant_hz": dominant*rate/len(samples), "bin_hz": rate/len(samples), "mean_square": float(np.mean(samples**2)),
            "one_sided_power": power.tolist(), "peak_beyond_declared_band": dominant*rate/len(samples) > bandwidth}


def _quantum(d):
    if d["lesson"] == "bell":
        # The lesson fixes the preparation and both measurement axes.
        a = 1/math.sqrt(2)
        amplitudes = {"00": a, "01": 0., "10": 0., "11": a}
    elif d["lesson"] == "rotate":
        angle = math.radians(number(d["angle_degrees"],-360,360))/2
        amplitudes = {"0": math.cos(angle), "1": math.sin(angle)}
    else:
        raise Blocked("Choose a single rotation or the fixed Bell-pair lesson.")
    require(set(d) <= {"lesson", "angle_degrees"})
    return {"lesson": d["lesson"], "real_amplitudes": amplitudes, "probabilities": {k:v*v for k,v in amplitudes.items()}}


def _diagram(d):
    if set(d) != {"molecule"} or d["molecule"] not in ("water", "carbon dioxide"):
        raise Blocked("Only the two built-in classroom diagrams are available.")
    water = d["molecule"] == "water"
    atoms = [("H",60,150),("O",160,70),("H",260,150)] if water else [("O",55,105),("C",160,105),("O",265,105)]
    atoms_svg = []
    for i,(label,x,y) in enumerate(atoms):
        pigment = {"H":"#bedefa","O":"#ef8c8a","C":"#babfc9"}[label]
        atoms_svg.append(f'<circle cx="{x}" cy="{y}" r="28" fill="{pigment}"/>'
                         f'<text x="{x}" y="{y+7}" text-anchor="middle" font-size="20">{label}</text>')
    links = "M60 150L160 70L260 150" if water else "M55 98H265M55 112H265"
    graphic = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 210">'
               f'<title>{d["molecule"]}, schematic</title><path d="{links}" stroke="#4a5363" stroke-width="5" fill="none"/>'
               + "".join(atoms_svg) + '</svg>')
    return {"formula": "H2O" if water else "CO2", "schematic": True, "docking_performed": False}, {"molecule.svg": graphic}


def _inventory(d):
    if set(d) != {"inventory"}:
        raise Blocked("Only aggregate archive metadata are supported. Sequence-level work is unavailable.")
    rows = records(d["inventory"], "bin records length_sum complete", 100)
    count = length = complete = 0
    for row in rows:
        require(set(row) == {"bin", "records", "length_sum", "complete"})
        integer(row["bin"], 1, 100000)
        n = integer(row["records"], 1, 1_000_000)
        count += n
        length += integer(row["length_sum"], n, 10**12)
        complete += integer(row["complete"], 0, n)
    require(len({row["bin"] for row in rows}) == len(rows))
    return {"record_count": count, "mean_reported_length": length/count, "completeness": complete/count,
            "source_inventory": fingerprint(rows), "metadata_only": True}


def _weather(d):
    import numpy as np
    rows = [[number(v,-100,100) for v in entries(row,64)] for row in entries(d["grid_c"],64)]
    require(len(rows) >= 3 and len({len(r) for r in rows}) == 1 and len(rows[0]) >= 3)
    field = np.asarray(rows, dtype=float)
    original = float(field.mean())
    coefficient = number(d["coefficient"], .0001, .25)
    for _ in range(integer(d["steps"], 1, 240)):
        lap = sum(np.roll(field, k, axis) for k in (-1,1) for axis in (0,1)) - 4*field
        field = field + coefficient*lap
    return {"grid_c": field.tolist(), "initial_mean_c": original, "final_mean_c": float(field.mean()),
            "periodic_edges": True, "calibrated": False}


def _astro(d, root):
    import numpy as np
    frame = image(root, d["source"], 1_000_000)
    offset = integer(d["background_level"],0,254)
    intensity = np.maximum(0,np.asarray(frame.convert("L"), dtype=float)-offset)
    total = float(intensity.sum())
    require(total > 0, "No source above background.")
    y, x = np.indices(intensity.shape)
    px = float(np.sum(x*intensity))/total
    py = float(np.sum(y*intensity))/total
    scale = number(d["degrees_per_pixel"],1e-8,.01)
    ra = (number(d["ra0"],0,360) + px*scale)%360
    dec = number(d["dec0"],-90,90) - py*scale
    require(-90 <= dec <= 90)
    return {"centroid_px": [px,py], "linear_sky_degrees": [ra,dec], "background_subtracted_flux": total,
            "sha256": digest(source(root,d["source"])), "projection": "linear small-field approximation"}


def _constraints(d):
    values = {r["id"]: r for r in records(d["measurements"], "id value unit", 300, unique="id")}
    rows = []
    for row in records(d["criteria"], "id min max unit", 200, unique="id"):
        measure = values[row["id"]]
        require(key(row["unit"]) == measure["unit"], "Supply matching units.")
        low, high, value = number(row["min"]), number(row["max"]), number(measure["value"])
        require(low <= high)
        rows.append({"id": row["id"], "unit": row["unit"], "value": value,
                     "within": low <= value <= high, "nearest_margin": min(value-low, high-value)})
    return {"checks": rows, "review": [r["id"] for r in rows if not r["within"]], "certified": False}


def _matrix(d):
    tests = []
    for row in records(d["requirements"], "id low high delta unit risk", 100, unique="id"):
        low, high, step = number(row["low"]), number(row["high"]), number(row["delta"],1e-6,1000)
        require(low < high and row["risk"] in ("low", "medium", "high") and low-step < low and high+step > high)
        for i, value in enumerate([low-step,low,(low+high)/2,high,high+step],1):
            tests.append({"id": row["id"] + "-" + str(i), "requirement": row["id"], "risk": row["risk"],
                          "value": value, "unit": key(row["unit"]), "expected_within": low <= value <= high})
    return {"cases": tests, "executed": False}


def _tradeoffs(d):
    metrics = records(d["criteria"], "id direction min max weight", 20, unique="id")
    total = math.fsum(number(r["weight"],.00001,100) for r in metrics)
    scores = []
    for design in records(d["designs"], "id metrics", 100, unique="id"):
        require(set(design["metrics"]) == {m["id"] for m in metrics})
        components, excluded = {}, []
        for rule in metrics:
            ident = rule["id"]
            low, high, value = number(rule["min"]), number(rule["max"]), number(design["metrics"][ident])
            require(low < high and rule["direction"] in ("min","max"))
            if not low <= value <= high:
                excluded.append(ident)
                continue
            normalized = (value-low)/(high-low)
            if rule["direction"] == "min":
                normalized = 1-normalized
            components[ident] = normalized*rule["weight"]/total
        scores.append({"id": design["id"], "components": components, "excluded": excluded,
                       "score": math.fsum(components.values()) if not excluded else None})
    return {"ranked": sorted(scores,key=lambda r:(r["score"] is None,-(r["score"] or 0),r["id"])), "review_required": True}


def _experiment(d, root):
    setup = evidence(root, d["plan"])
    tolerance = number(setup["tolerance"],1e-6,1)
    first = _monte(setup["parameters"])
    verify = _monte({**setup["parameters"], "seed": integer(setup["replicate_seed"],0,2**31-1)})
    require(first["seed"] != verify["seed"])
    return {"plan_digest": d["plan"]["sha256"], "runs": [first,verify], "within_tolerance": all(
        abs(x["estimate"]-x["analytic"]) <= tolerance for x in (first,verify)), "tolerance": tolerance}


def _coupled(d):
    base = number(d["ohms"], 100, 10000)
    volts = number(d["volts"],.1,5)
    capacity = number(d["heat_capacity_j_k"],.1,100)
    thermal = number(d["cooling_w_k"],.001,1)
    coefficient = number(d["coefficient_per_k"],0,.02)
    duration = number(d["seconds"],.1,60)
    count = integer(d["steps"],10,1200)
    dt = duration/count
    require(dt * thermal/capacity <= .25, "Choose a smaller simulation step.")

    def trial(gain):
        rise = supplied = lost = 0.
        trace = [[0.,0.,base]]
        for i in range(count):
            resistance = base*(1+gain*rise)
            incoming, outgoing = volts**2/resistance*dt, thermal*rise*dt
            supplied += incoming
            lost += outgoing
            rise += (incoming-outgoing)/capacity
            trace.append([(i+1)*dt,rise,base*(1+gain*rise)])
        return trace, supplied, lost

    trace, supplied, lost = trial(coefficient)
    constant, _, _ = trial(0)
    return {"series_seconds_delta_k_ohms": trace, "supplied_j": supplied, "lost_j": lost,
            "stored_j": trace[-1][1]*capacity, "coupling_effect_k": trace[-1][1]-constant[-1][1]}


def render(n, d, root):
    if n in (449,452):
        return (_coupon if n == 449 else _diagram)(d)
    if n in (455,459):
        return (_astro if n == 455 else _experiment)(d,root), {}
    evaluate = {441: _symbolic, 442: _numeric, 443: _monte, 444: _ode, 445: _pendulum,
                446: _bar, 447: _channel, 448: _circuit, 450: _spectrum, 451: _quantum, 453: _inventory,
                454: _weather, 456: _constraints, 457: _matrix, 458: _tradeoffs, 460: _coupled}[n]
    return evaluate(d), {}


def verify(n, d, r, extra, root):
    if n == 441:
        coeff = [Fraction(x) for x in r["coefficients"]]
        values = d["coefficients"]
        if d["operation"] == "integrate":
            return [i*v for i,v in enumerate(coeff) if i] == values
        return (len(values) == 1 and coeff == [0]) or [v/i for i,v in enumerate(coeff,1)] == values[1:]
    if n == 442:
        if d["operation"] == "root":
            return abs(r["value"]) <= 1e-7 and d["low"] <= r["x"] <= d["high"]
        return all(r["value"] <= _poly(d["coefficients"], x)+1e-7 for x in (d["low"],d["high"]))
    if n == 443:
        return d["low"] <= r["analytic"] <= d["high"] if d["moment"] == 1 else (
            r["analytic"] >= 0 and r["approximate_95_interval"][0] <= r["estimate"] <= r["approximate_95_interval"][1])
    if n == 444:
        return r["half_step_error"] <= r["absolute_error"]+1e-9 and len(r["trajectory"]) == d["steps"]+1
    if n == 445:
        return all(math.isclose(math.hypot(x,y),d["length_m"]) for _,x,y in r["positions_seconds_xy_m"]) and (
            r["max_energy_error"] <= .005*r["initial_joules"]+1e-10)
    if n == 446:
        return (math.isclose(r["displacement_m"][-1],r["predicted_tip_m"]) and
                math.isclose(r["refined_tip_m"],r["predicted_tip_m"]) and math.isclose(r["reaction_n"],-d["force_n"]))
    if n == 447:
        return (r["velocity_m_s"][0] == r["velocity_m_s"][-1] == 0
                and abs(r["refined_flux"]-r["analytic_flux"]) <= abs(r["flux_per_width"]-r["analytic_flux"]))
    if n == 448:
        return all(math.isclose(v + d["ohms"]*current,d["volts"]) for _,v,current in r["waveform"])
    if n == 449:
        layer = read(root,extra[1])
        return (r["required_clearance_mm"] <= r["actual_edge_clearance_mm"] and layer.endswith("M02*\n")
                and layer.count("D03*") == 2 and layer.count("D01*") == 1 and r["bom"][0]["quantity"] == 2)
    if n == 450:
        return math.isclose(sum(r["one_sided_power"]),r["mean_square"],abs_tol=1e-12)
    if n == 451:
        return math.isclose(sum(r["probabilities"].values()),1.) and len(r["probabilities"]) <= 4
    if n == 452:
        return not r["docking_performed"] and read(root,extra[0]).count("<circle") == 3
    if n == 453:
        return r["metadata_only"] and r["record_count"] == sum(x["records"] for x in d["inventory"])
    if n == 454:
        return math.isclose(r["initial_mean_c"],r["final_mean_c"],abs_tol=1e-9)
    if n == 455:
        w,h = image(root,d["source"]).size
        x,y = r["centroid_px"]
        return 0 <= x < w and 0 <= y < h and r["background_subtracted_flux"] > 0
    if n == 456:
        return all(c["within"] == (c["nearest_margin"] >= 0) for c in r["checks"])
    if n == 457:
        return all(sum(t["requirement"] == req["id"] and t["expected_within"] for t in r["cases"]) == 3
                   for req in d["requirements"]) and not r["executed"]
    if n == 458:
        return all(item["score"] is None if item["excluded"] else 0 <= item["score"] <= 1.00000001 for item in r["ranked"])
    if n == 459:
        return len({x["seed"] for x in r["runs"]}) == 2 and r["runs"][0]["analytic"] == r["runs"][1]["analytic"]
    return math.isclose(r["stored_j"],r["supplied_j"]-r["lost_j"],abs_tol=1e-10)


def example(n, root):
    params = {"seed": 2026, "low": 0, "high": 1, "moment": 2, "count": 3000}
    if n == 455:
        from PIL import Image
        frame = Image.new("RGB", (24,20),(5,5,5))
        for x,y,v in [(12,8,220),(11,8,80),(13,8,80),(12,7,80),(12,9,80)]:
            frame.putpixel((x,y),(v,v,v))
        return {"source": save_image(root,"sky.png",frame), "background_level": 5, "ra0": 25., "dec0": 45., "degrees_per_pixel": .001}
    if n == 459:
        return {"plan": fixture(root,"analytic-plan",{"parameters": params,"replicate_seed": 2027,"tolerance": .03})}
    return {
        441: {"coefficients": [2,3,5], "operation": "integrate"},
        442: {"coefficients": [-2,0,1], "operation": "root", "low": 0, "high": 2},
        443: params,
        444: {"initial": 3., "rate": .5, "duration": 5, "steps": 20},
        445: {"angle_degrees": 20, "mass_kg": .1, "length_m": .5, "seconds": 2, "steps": 500},
        446: {"length_m": .2, "area_m2": .01, "force_n": 5, "modulus_pa": 1e6, "elements": 6},
        447: {"gap_m": .03, "viscosity_pa_s": .5, "gradient_pa_m": .2, "intervals": 20},
        448: {"ohms": 1000, "microfarads": 20, "volts": 3},
        449: {"spacing_mm": 10, "trace_mm": .5, "edge_clearance_mm": 2},
        450: {"samples": [math.sin(2*math.pi*i/16) for i in range(256)], "sample_rate": 256, "declared_bandwidth_hz": 32},
        451: {"lesson": "rotate", "angle_degrees": 90},
        452: {"molecule": "water"},
        453: {"inventory": [{"bin": 1, "records": 15, "length_sum": 350, "complete": 14},
                            {"bin": 2, "records": 5, "length_sum": 170, "complete": 2}]},
        454: {"grid_c": [[22,22,22],[22,26,22],[22,22,22]], "coefficient": .15, "steps": 4},
        456: {"measurements": [{"id": "s", "value": 28, "unit": "ms"}],
              "criteria": [{"id": "s", "min": 10, "max": 25, "unit": "ms"}]},
        457: {"requirements": [{"id": "latency", "unit": "ms", "low": 10, "high": 40, "delta": 1, "risk": "medium"}]},
        458: {"criteria": [{"id": "cost", "min": 1, "max": 5, "direction": "min", "weight": 1},
                           {"id": "coverage", "min": 0, "max": 100, "direction": "max", "weight": 2}],
              "designs": [{"id": "a", "metrics": {"cost": 3, "coverage": 90}},
                          {"id": "b", "metrics": {"cost": 5, "coverage": 80}}]},
        460: {"ohms": 200, "volts": 2, "heat_capacity_j_k": 1., "cooling_w_k": .02, "coefficient_per_k": .01,
              "seconds": 20, "steps": 100},
    }[n]


TOOLS = family(SPECS, render, example, verify)
