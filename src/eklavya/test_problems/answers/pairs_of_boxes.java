import java.util.*;

class Solution {
    public long solution(int[] weights, int size) {
        Map<Integer, Integer> seen = new HashMap<>();
        long pairs = 0;
        for (int w : weights) {
            int rest = w % size;
            pairs += seen.getOrDefault((size - rest) % size, 0);
            seen.merge(rest, 1, Integer::sum);
        }
        return pairs;
    }
}
