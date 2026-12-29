import java.util.*;

class Solution {
    public long solution(int[] sizes) {
        PriorityQueue<Long> files = new PriorityQueue<>();
        for (int size : sizes) {
            files.add((long) size);
        }
        long total = 0;
        while (files.size() > 1) {
            long joined = files.poll() + files.poll();
            total += joined;
            files.add(joined);
        }
        return total;
    }
}
