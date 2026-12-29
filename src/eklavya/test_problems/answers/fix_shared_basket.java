import java.util.*;

class Solution {
    public int[][] solution(int rows, int cols, int[][] bookings) {
        int[][] plan = new int[rows][cols];
        for (int[] booking : bookings) {
            int r = booking[0], c = booking[1];
            if (r >= 0 && r < rows && c >= 0 && c < cols) {
                plan[r][c]++;
            }
        }
        return plan;
    }
}
