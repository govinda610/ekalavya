import java.util.*;

class Solution {
    public long solution(int n, int[][] roads) {
        List<List<int[]>> near = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            near.add(new ArrayList<>());
        }
        for (int[] road : roads) {
            near.get(road[0]).add(new int[] {road[1], road[2]});
            near.get(road[1]).add(new int[] {road[0], road[2]});
        }
        // a state is a town together with whether the voucher is used: 2 * town + used
        long[] best = new long[2 * n];
        Arrays.fill(best, Long.MAX_VALUE);
        best[0] = 0;
        PriorityQueue<long[]> queue = new PriorityQueue<>((a, b) -> Long.compare(a[0], b[0]));
        queue.add(new long[] {0, 0});
        while (!queue.isEmpty()) {
            long[] next = queue.poll();
            long cost = next[0];
            int state = (int) next[1];
            if (cost > best[state]) {
                continue;
            }
            int town = state / 2, used = state % 2;
            if (town == n - 1) {
                return cost;
            }
            for (int[] road : near.get(town)) {
                relax(best, queue, 2 * road[0] + used, cost + road[1]);
                if (used == 0) {
                    relax(best, queue, 2 * road[0] + 1, cost + road[1] / 2);
                }
            }
        }
        return -1;
    }

    private void relax(long[] best, PriorityQueue<long[]> queue, int state, long cost) {
        if (cost < best[state]) {
            best[state] = cost;
            queue.add(new long[] {cost, state});
        }
    }
}
