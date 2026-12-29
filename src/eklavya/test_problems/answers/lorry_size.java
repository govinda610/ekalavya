import java.util.*;

class Solution {
    public int solution(int[] weights, int trips) {
        int low = 0, high = 0;
        for (int w : weights) {
            low = Math.max(low, w);
            high += w;
        }
        while (low < high) {
            int mid = (low + high) / 2;
            if (tripsNeeded(weights, mid) <= trips) {
                high = mid;
            } else {
                low = mid + 1;
            }
        }
        return low;
    }

    private int tripsNeeded(int[] weights, int limit) {
        int trips = 1, load = 0;
        for (int w : weights) {
            if (load + w > limit) {
                trips++;
                load = 0;
            }
            load += w;
        }
        return trips;
    }
}
