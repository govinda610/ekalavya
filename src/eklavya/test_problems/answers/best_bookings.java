import java.util.*;

class Solution {
    public int solution(int[][] requests) {
        int[][] byEnd = requests.clone();
        Arrays.sort(byEnd, (a, b) -> Integer.compare(a[1], b[1]));
        int n = byEnd.length;
        int[] best = new int[n + 1];   // best[i]: most money from the first i requests
        for (int i = 0; i < n; i++) {
            int before = countEndingBy(byEnd, i, byEnd[i][0]);
            best[i + 1] = Math.max(best[i], best[before] + byEnd[i][2]);
        }
        return best[n];
    }

    private int countEndingBy(int[][] byEnd, int size, int time) {
        int low = 0, high = size;
        while (low < high) {
            int mid = (low + high) / 2;
            if (byEnd[mid][1] <= time) {
                low = mid + 1;
            } else {
                high = mid;
            }
        }
        return low;
    }
}
