import java.util.*;

class Solution {
    public int[] solution(int[] needs, int tills) {
        // each entry is {time the till is free, till number}
        PriorityQueue<int[]> free = new PriorityQueue<>(
                (a, b) -> a[0] != b[0] ? Integer.compare(a[0], b[0]) : Integer.compare(a[1], b[1]));
        for (int i = 0; i < tills; i++) {
            free.add(new int[] {0, i});
        }
        int[] worked = new int[tills];
        for (int need : needs) {
            int[] till = free.poll();
            worked[till[1]] += need;
            free.add(new int[] {till[0] + need, till[1]});
        }
        return worked;
    }
}
