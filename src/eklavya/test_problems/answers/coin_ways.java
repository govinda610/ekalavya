import java.util.*;

class Solution {
    public int solution(int[] values, int price) {
        int[] best = new int[price + 1];
        Arrays.fill(best, price + 1);
        best[0] = 0;
        for (int v : values) {
            for (int p = v; p <= price; p++) {
                best[p] = Math.min(best[p], best[p - v] + 1);
            }
        }
        return best[price] > price ? -1 : best[price];
    }
}
