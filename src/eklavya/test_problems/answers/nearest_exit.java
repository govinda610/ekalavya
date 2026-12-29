import java.util.*;

class Solution {
    public int solution(String[] plan) {
        int rows = plan.length, cols = plan[0].length();
        int[] distance = new int[rows * cols];
        Arrays.fill(distance, -1);
        Deque<Integer> queue = new ArrayDeque<>();
        int open = 0;
        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < cols; c++) {
                if (plan[r].charAt(c) != '#') {
                    open++;
                }
                if (plan[r].charAt(c) == 'E') {
                    distance[r * cols + c] = 0;
                    queue.add(r * cols + c);
                }
            }
        }
        int[][] moves = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
        int reached = queue.size();
        int worst = 0;
        while (!queue.isEmpty()) {
            int tile = queue.poll();
            for (int[] move : moves) {
                int r = tile / cols + move[0], c = tile % cols + move[1];
                if (r >= 0 && r < rows && c >= 0 && c < cols && plan[r].charAt(c) != '#' && distance[r * cols + c] < 0) {
                    worst = distance[tile] + 1;
                    distance[r * cols + c] = worst;
                    queue.add(r * cols + c);
                    reached++;
                }
            }
        }
        return reached == open ? worst : -1;
    }
}
