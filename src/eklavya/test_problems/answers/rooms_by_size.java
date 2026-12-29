import java.util.*;

class Solution {
    public int[] solution(String[] plan) {
        int rows = plan.length, cols = plan[0].length();
        boolean[][] seen = new boolean[rows][cols];
        int[][] moves = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
        List<Integer> sizes = new ArrayList<>();
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < cols; c++) {
                if (plan[r].charAt(c) == '#' || seen[r][c]) {
                    continue;
                }
                Deque<int[]> stack = new ArrayDeque<>();
                stack.push(new int[] {r, c});
                seen[r][c] = true;
                int size = 0;
                while (!stack.isEmpty()) {
                    int[] tile = stack.pop();
                    size++;
                    for (int[] move : moves) {
                        int y = tile[0] + move[0], x = tile[1] + move[1];
                        if (y >= 0 && y < rows && x >= 0 && x < cols && plan[y].charAt(x) == '.' && !seen[y][x]) {
                            seen[y][x] = true;
                            stack.push(new int[] {y, x});
                        }
                    }
                }
                sizes.add(size);
            }
        }
        sizes.sort(Collections.reverseOrder());
        return sizes.stream().mapToInt(Integer::intValue).toArray();
    }
}
