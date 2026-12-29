import java.util.*;

class Solution {
    public int solution(int[] orders) {
        int best = 0, run = 0;
        for (int i = 0; i < orders.length; i++) {
            run = i > 0 && orders[i] > orders[i - 1] ? run + 1 : 1;
            best = Math.max(best, run);
        }
        return best;
    }
}
