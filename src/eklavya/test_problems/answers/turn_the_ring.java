import java.util.*;

class Solution {
    public int[][] solution(int[][] grid, int k) {
        int rows = grid.length, cols = grid[0].length;
        List<int[]> ring = new ArrayList<>();
        for (int c = 0; c < cols; c++) ring.add(new int[] {0, c});
        for (int r = 1; r < rows; r++) ring.add(new int[] {r, cols - 1});
        for (int c = cols - 2; c >= 0; c--) ring.add(new int[] {rows - 1, c});
        for (int r = rows - 2; r > 0; r--) ring.add(new int[] {r, 0});

        int[][] turned = new int[rows][];
        for (int r = 0; r < rows; r++) {
            turned[r] = grid[r].clone();
        }
        int length = ring.size();
        for (int i = 0; i < length; i++) {
            int[] from = ring.get(i);
            int[] to = ring.get((i + k % length) % length);
            turned[to[0]][to[1]] = grid[from[0]][from[1]];
        }
        return turned;
    }
}
