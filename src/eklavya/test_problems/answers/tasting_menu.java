import java.util.*;

class Solution {
    public int solution(int[] kinds, int k) {
        Map<Integer, Integer> counts = new HashMap<>();
        int left = 0, best = 0;
        for (int right = 0; right < kinds.length; right++) {
            counts.merge(kinds[right], 1, Integer::sum);
            while (counts.size() > k) {
                // returning null removes the kind once none of it is left
                counts.computeIfPresent(kinds[left++], (kind, count) -> count == 1 ? null : count - 1);
            }
            best = Math.max(best, right - left + 1);
        }
        return best;
    }
}
