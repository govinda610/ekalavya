import heapq


def plan(n: int, meetings: list[tuple[int, int]]) -> list[tuple[int, int, int]]:
    free, busy = list(range(n)), []                  # heaps of room, and of (free from, room)
    result: list = [None] * len(meetings)
    for i in sorted(range(len(meetings)), key=lambda i: meetings[i]):
        start, end = meetings[i]
        while busy and busy[0][0] <= start:
            heapq.heappush(free, heapq.heappop(busy)[1])
        if free:
            room, begin = heapq.heappop(free), start
        else:
            begin, room = heapq.heappop(busy)
        result[i] = (room, begin, begin + end - start)
        heapq.heappush(busy, (begin + end - start, room))
    return result


def busiest(n: int, meetings: list[tuple[int, int]]) -> int:
    counts = [0] * n
    for room, _, _ in plan(n, meetings):
        counts[room] += 1
    return counts.index(max(counts))
