def intersect_sorted(a: list[int], b: list[int]) -> list[int]:
    res: list[int] = []
    i = j = 0
    na, nb = len(a), len(b)
    while i < na and j < nb:
        if a[i] == b[j]:
            res.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            i += 1
        else:
            j += 1
    return res


def union_sorted(a: list[int], b: list[int]) -> list[int]:
    res: list[int] = []
    i = j = 0
    na, nb = len(a), len(b)
    while i < na and j < nb:
        if a[i] == b[j]:
            res.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            res.append(a[i])
            i += 1
        else:
            res.append(b[j])
            j += 1
    res.extend(a[i:])
    res.extend(b[j:])
    return res


def diff_sorted(a: list[int], b: list[int]) -> list[int]:
    res: list[int] = []
    i = j = 0
    na, nb = len(a), len(b)
    while i < na and j < nb:
        if a[i] == b[j]:
            i += 1
            j += 1
        elif a[i] < b[j]:
            res.append(a[i])
            i += 1
        else:
            j += 1
    res.extend(a[i:])
    return res


def intersect_galloping(a: list[int], b: list[int]) -> list[int]:
    if not a or not b:
        return []
    if len(a) > len(b):
        a, b = b, a

    res: list[int] = []
    pos, nb = 0, len(b)
    for x in a:
        if pos >= nb:
            break
        if b[pos] < x:
            step = 1
            while pos + step < nb and b[pos + step] < x:
                pos += step
                step <<= 1
            lo, hi = pos + 1, min(pos + step, nb - 1)
            while lo <= hi:
                mid = (lo + hi) >> 1
                if b[mid] < x:
                    lo = mid + 1
                else:
                    hi = mid - 1
            pos = lo
        if pos < nb and b[pos] == x:
            res.append(x)
            pos += 1
    return res