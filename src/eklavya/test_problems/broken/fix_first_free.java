import java.util.*;

class Solution {
    public int solution(int[] times, int t) {
        int low = 0, high = times.length - 1;
        while (low < high) {
            int mid = (low + high) / 2;
            if (times[mid] <= t) {
                low = mid;
            } else {
                high = mid - 1;
            }
        }
        return low;
    }
}
