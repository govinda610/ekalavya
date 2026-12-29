import java.util.*;

class Solution {
    public long solution(int[] homes, int far) {
        int[] sorted = homes.clone();
        Arrays.sort(sorted);
        long pairs = 0;
        int left = 0;
        for (int right = 0; right < sorted.length; right++) {
            while (sorted[right] - sorted[left] > far) {
                left++;
            }
            pairs += right - left;
        }
        return pairs;
    }
}
