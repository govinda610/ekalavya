import java.util.*;

class Solution {
    public int solution(int[] times, int t) {
        int low = 0, high = times.length;
        while (low < high) {
            int mid = (low + high) / 2;
            if (times[mid] < t) {
                low = mid + 1;
            } else {
                high = mid;
            }
        }
        return low;
    }
}
