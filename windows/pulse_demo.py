"""An offline, explicitly labelled example. Never stored in the user's database."""

import math
import random


def example(now):
    rng = random.Random(17)
    gib = 1024**3
    base = dict(
        node="atlas-prod-01",
        os="Ubuntu 24.04 LTS",
        kernel="6.8.0-51-generic · x86_64",
        model="AMD EPYC 7313P",
        cores=8,
        ram=16 * gib,
        disk=256 * gib,
        used=108 * gib,
        swap=2 * gib,
        sf=2 * gib,
        boot="demo",
        load="0.72  0.81  0.69",
    )
    samples = []
    events = []
    for i in range(1440):
        ts = now - (1439 - i) * 60
        cpu = (
            24
            + 9 * math.sin(i * 0.22)
            + 5 * math.sin(i * 0.66)
            + 3 * math.sin(i * 0.044)
            + rng.uniform(-2.2, 2.2)
        )
        cpu += 30 * math.exp(-(((i % 51 - 20) / 3) ** 2)) + 15 * math.exp(
            -(((i % 37 - 11) / 4) ** 2)
        )
        ram = (
            47
            + 5 * math.sin(i * 0.081)
            + 3 * math.sin(i * 0.28)
            + 1.2 * math.cos(i * 0.9)
        )
        m = dict(
            base,
            cpu=round(cpu, 1),
            free=int(base["ram"] * (1 - ram / 100)),
            up=12 * 86400 + 6 * 3600 + i * 60,
            rx=32 * gib + i * 743123,
            tx=13 * gib + i * 248234,
        )
        state = "down" if i in (780, 781) else "error" if i == 1327 else "ok"
        event = {
            780: "Порт недоступен",
            782: "Связь восстановлена",
            1327: "Ошибка сбора метрик",
            1328: "Связь восстановлена",
        }.get(i, "")
        s = dict(
            time=ts,
            state=state,
            ms=None if state == "down" else 14 + i % 5,
            metrics=m if state == "ok" else {},
            error="Тайм-аут SSH" if state == "error" else "",
            event=event,
        )
        samples.append(s)
        if event:
            events.append(dict(s, id="demo", name="atlas-prod-01", host="192.0.2.24"))
    return (
        dict(
            id="demo",
            name="atlas-prod-01",
            host="192.0.2.24",
            port=22,
            user="monitor",
            pin="",
            latest=samples[-1],
            last_good=samples[-1],
            availability=100 * 1438 / 1440,
        ),
        samples,
        events[::-1],
    )
