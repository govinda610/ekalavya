import java.util.*;

class Solution {
    public long solution(int[] moves, int goal) {
        Map<Long, Integer> seen = new HashMap<>();
        seen.put(0L, 1);
        long total = 0;
        long found = 0;
        for (int move : moves) {
            total += move;
            found += seen.getOrDefault(total - goal, 0);
            seen.merge(total, 1, Integer::sum);
        }
        return found;
    }
}
