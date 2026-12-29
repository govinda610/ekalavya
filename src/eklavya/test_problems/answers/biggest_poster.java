import java.util.*;

class Solution {
    public long solution(int[] heights) {
        int n = heights.length;
        int[] stack = new int[n];   // positions with rising heights
        int top = 0;
        long best = 0;
        for (int i = 0; i <= n; i++) {
            int height = i < n ? heights[i] : -1;
            while (top > 0 && heights[stack[top - 1]] >= height) {
                int tall = heights[stack[--top]];
                int width = top == 0 ? i : i - stack[top - 1] - 1;
                best = Math.max(best, (long) tall * width);
            }
            if (i < n) {
                stack[top++] = i;
            }
        }
        return best;
    }
}
