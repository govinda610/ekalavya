import java.util.*;

class Solution {
    public int[] solution(int n, int[][] changes) {
        int[] difference = new int[n + 1];
        for (int[] change : changes) {
            difference[change[0]] += change[2];
            difference[change[1] + 1] -= change[2];
        }
        int[] prices = new int[n];
        int price = 0;
        for (int i = 0; i < n; i++) {
            price += difference[i];
            prices[i] = price;
        }
        return prices;
    }
}
