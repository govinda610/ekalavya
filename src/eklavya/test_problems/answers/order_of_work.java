import java.util.*;

class Solution {
    public int[] solution(int n, int[][] rules) {
        List<List<Integer>> after = new ArrayList<>();
        for (int i = 0; i < n; i++) {
            after.add(new ArrayList<>());
        }
        int[] waits = new int[n];
        for (int[] rule : rules) {
            after.get(rule[0]).add(rule[1]);
            waits[rule[1]]++;
        }
        PriorityQueue<Integer> ready = new PriorityQueue<>();
        for (int i = 0; i < n; i++) {
            if (waits[i] == 0) {
                ready.add(i);
            }
        }
        int[] order = new int[n];
        int done = 0;
        while (!ready.isEmpty()) {
            int job = ready.poll();
            order[done++] = job;
            for (int later : after.get(job)) {
                if (--waits[later] == 0) {
                    ready.add(later);
                }
            }
        }
        return done == n ? order : new int[0];
    }
}
