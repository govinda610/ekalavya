import java.util.*;

class Solution {
    public int[] solution(int[] prices) {
        int[] above = new int[prices.length];
        int low = prices[0];
        for (int i = 0; i < prices.length; i++) {
            low = Math.min(low, prices[i]);
            above[i] = prices[i] - low;
        }
        return above;
    }
}
