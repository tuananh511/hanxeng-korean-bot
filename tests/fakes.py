import random


class FakeStore:
    """Redis giả trong bộ nhớ, đủ cho các lệnh bot dùng."""

    def __init__(self):
        self.kv, self.lists, self.sets, self.hashes = {}, {}, {}, {}
        self.zsets = {}

    def cmd(self, *args):
        return getattr(self, "_" + args[0].lower())(*args[1:])

    def tx(self, *commands):
        return [self.cmd(*c) for c in commands]

    def _get(self, k):
        return self.kv.get(k)

    def _set(self, k, v, *opts):
        if "NX" in opts and k in self.kv:
            return None
        self.kv[k] = v
        return "OK"

    def _del(self, *keys):
        for k in keys:
            self.kv.pop(k, None)
            self.lists.pop(k, None)

    def _llen(self, k):
        return len(self.lists.get(k, []))

    def _lrange(self, k, start, end):
        items = self.lists.get(k, [])
        end = len(items) - 1 if end == -1 else end
        return items[start:end + 1]

    def _ltrim(self, k, start, end):
        items = self.lists.get(k, [])
        end = len(items) - 1 if end == -1 else end
        self.lists[k] = items[start:end + 1]

    def _rpush(self, k, v):
        self.lists.setdefault(k, []).append(v)

    def _lpush(self, k, v):
        self.lists.setdefault(k, []).insert(0, v)

    def _sadd(self, k, v):
        self.sets.setdefault(k, set()).add(v)

    def _scard(self, k):
        return len(self.sets.get(k, set()))

    def _smembers(self, k):
        return list(self.sets.get(k, set()))

    def _sismember(self, k, v):
        return 1 if v in self.sets.get(k, set()) else 0

    def _hset(self, k, f, v):
        self.hashes.setdefault(k, {})[f] = str(v)

    def _hget(self, k, f):
        return self.hashes.get(k, {}).get(f)

    def _hmget(self, k, *fields):
        return [self._hget(k, f) for f in fields]

    def _hvals(self, k):
        return list(self.hashes.get(k, {}).values())

    def _mget(self, *keys):
        return [self.kv.get(k) for k in keys]

    def _getdel(self, k):
        return self.kv.pop(k, None)

    def _incr(self, k):
        self.kv[k] = str(int(self.kv.get(k, 0)) + 1)
        return int(self.kv[k])

    def _expire(self, k, ttl):
        return 1

    # sorted set: {tên: {phần tử: điểm}}
    def _zadd(self, k, *args):
        gt = args[0] == "GT"
        score, member = args[-2:]
        z = self.zsets.setdefault(k, {})
        if not gt or score > z.get(member, float("-inf")):
            z[member] = score

    def _zincrby(self, k, by, member):
        z = self.zsets.setdefault(k, {})
        z[member] = z.get(member, 0) + by

    def _zrem(self, k, member):
        self.zsets.get(k, {}).pop(member, None)

    def _ranked(self, k):
        return sorted(self.zsets.get(k, {}).items(), key=lambda item: (item[1], item[0]))

    def _zcount(self, k, lo, hi):
        return sum(float(lo) <= s <= float(hi) for _, s in self._ranked(k))

    def _zrangebyscore(self, k, lo, hi, _limit, offset, count):
        return [m for m, s in self._ranked(k) if float(lo) <= s <= float(hi)][offset:offset + count]

    def _zrevrangebyscore(self, k, hi, lo, _limit, offset, count):
        return [m for m, s in reversed(self._ranked(k)) if float(lo) <= s <= float(hi)][offset:offset + count]

    def _zrevrange(self, k, start, end):
        return [m for m, _ in reversed(self._ranked(k))][start:end + 1]

    def _srandmember(self, k, count):
        items = sorted(self.sets.get(k, set()))
        return random.sample(items, min(count, len(items)))

    def _lrem(self, k, count, v):
        self.lists[k] = [x for x in self.lists.get(k, []) if x != v]
