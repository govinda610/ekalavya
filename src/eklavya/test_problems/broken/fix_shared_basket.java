import java.util.*;

class Solution {
    public int[][] solution(int rows, int cols, int[][] bookings) {
        int[][] plan = new int[rows][];
        Arrays.fill(plan, new int[cols]);
        for (int[] b : bookings) {
            if (b[0] <= rows && b[1] <= cols) {
                plan[b[0]][b[1]]++;
            }
        }
        return plan;
    }
}
