"""Read-only equipment quality and speed inventory; never equips or upgrades."""
from collections import Counter
from itertools import product
import time

from . import plans, stats

REFERENCE_ROLE = {'StaticID': 'H153', 'LV': 60, 'AwakenLV': 6}
GRADES = (('大毕业', 62), ('小毕业', 57), ('及格', 48), ('入门', 40), ('待提升', 0))


def properties(equip, *, main=False):
    rows = (equip.get('SubProps') or {}).get('SourceValues') or []
    if main:
        rows = [equip.get('MainProp') or {}, *rows]
    values = Counter()
    for row in rows:
        key, value = row.get('PropertyType'), row.get('Value')
        if key and type(value) in (int, float):
            values[key] += value
    return values


def quality(equip):
    """Percentage-equivalent score, using the same fixed role for flat stats."""
    values = properties(equip)
    base = stats.role_base(REFERENCE_ROLE)
    points = {key: value * 100 for key, value in values.items() if key.endswith('Rate')}
    for key in ('Attack', 'Defence', 'HP'):
        points[key + 'Rate'] = points.get(key + 'Rate', 0) + values[key + 'Value'] / base[key] * 100
    offense = points.get('AttackRate', 0) + points.get('CriticalRate', 0) * 1.5 + points.get('CriticalDamageRate', 0) * 1.1
    tank = points.get('HPRate', 0) + points.get('DefenceRate', 0)
    dual = points.get('EffectHitRate', 0) + points.get('ResistanceRate', 0)
    speed = values['SpeedValue']
    score = round(offense + tank + dual + speed * 2, 1)
    return {'score': score, 'grade': next(name for name, threshold in GRADES if score >= threshold),
            'speed': speed, 'offense': offense, 'tank': tank, 'dual': dual}


def speed_builds(equips, *, require_speed=False):
    """Five successive fastest complete builds, consuming each item once.

    Only Speed and Revenge change out-of-combat speed. For each slot retain
    the fastest item in each of those set categories and in all other sets.
    Enumerating at most 3**6 combinations is therefore exact for each round.
    """
    remaining = [e for e in equips if (e.get('LV') or 0) >= 15 and plans.equip_slot(e) in plans.SLOTS]
    base_speed = stats.role_base(REFERENCE_ROLE)['Speed']
    innate = stats.role_mods({}, REFERENCE_ROLE).get('SpeedValue', 0)
    bonuses = {key: value['rates'].get('SpeedRate', 0)
               for key, value in stats.tables()['sets'].items() if value.get('rates', {}).get('SpeedRate')}
    results = []
    for _ in range(5):
        by_slot = {slot: {} for slot in plans.SLOTS}
        for equip in remaining:
            slot = plans.equip_slot(equip)
            category = equip.get('Set') if equip.get('Set') in bonuses else ''
            value = properties(equip, main=True)['SpeedValue']
            old = by_slot[slot].get(category)
            if old is None or value > old[0]:
                by_slot[slot][category] = (value, equip)
        if not all(by_slot.values()):
            break
        best, best_speed = None, -1
        for combination in product(*(list(by_slot[slot].values()) for slot in plans.SLOTS)):
            sets = Counter(equip.get('Set') for _, equip in combination)
            if require_speed and sets['Speed'] < 4:
                continue
            bonus = sum(sets[key] // stats.tables()['sets'][key]['count'] * value for key, value in bonuses.items())
            speed = base_speed * (1 + bonus) + innate + sum(value for value, _ in combination)
            if speed > best_speed:
                best, best_speed = combination, speed
        if best is None:
            break
        selected = {plans._oid(equip.get('_id')) for _, equip in best}
        results.append({'speed': int(best_speed + .5 + 1e-9), 'equipIds': [plans._oid(equip.get('_id')) for _, equip in best]})
        remaining = [equip for equip in remaining if plans._oid(equip.get('_id')) not in selected]
    return results


def overview(equips):
    rated = [(equip, quality(equip)) for equip in equips]
    maxed = [(equip, row) for equip, row in rated if (equip.get('LV') or 0) >= 15]
    axes = [
        {'label': '一速', 'value': max((row['speed'] for _, row in maxed), default=0), 'target': 30},
        {'label': '高速', 'value': sum(row['speed'] >= 16 for _, row in maxed), 'target': 20},
        {'label': '输出', 'value': sum(row['score'] >= 48 and row['offense'] >= 30 for _, row in maxed), 'target': 80},
        {'label': '肉装', 'value': sum(row['score'] >= 48 and row['tank'] >= 30 for _, row in maxed), 'target': 80},
        {'label': '双效', 'value': sum(row['dual'] >= 30 for _, row in maxed), 'target': 40},
        {'label': '半肉', 'value': sum(row['score'] >= 48 and row['offense'] >= 20 and row['tank'] >= 20 for _, row in maxed), 'target': 80},
    ]
    return {'updatedAt': int(time.time() * 1000), 'total': len(equips), 'maxed': len(maxed),
            'qualified': sum(row['score'] >= 48 for _, row in maxed),
            'small': sum(row['score'] >= 57 for _, row in maxed), 'large': sum(row['score'] >= 62 for _, row in maxed),
            'embryos': sum((equip.get('LV') or 0) < 15 and (row['score'] >= 20 or row['speed'] >= 4) for equip, row in rated),
            'speedCounts': [{'threshold': n, 'speedSet': sum(row['speed'] >= n and equip.get('Set') == 'Speed' for equip, row in maxed),
                             'all': sum(row['speed'] >= n for _, row in maxed)} for n in (16, 18, 20)],
            'axes': axes, 'power': round(sum(min(1, axis['value'] / axis['target']) for axis in axes) / 6 * 100, 1),
            'speedBuilds': speed_builds(equips), 'speedSetBuilds': speed_builds(equips, require_speed=True),
            'reference': '兔女郎爱莉卡 · Lv60 满觉醒 · 无羁绊'}
