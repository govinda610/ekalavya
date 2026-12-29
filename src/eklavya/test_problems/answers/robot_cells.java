import java.util.*;

class Solution {
    public int solution(int rows, int cols, String commands) {
        int[][] moves = {{0, 1}, {1, 0}, {0, -1}, {-1, 0}};
        int direction = 0, r = 0, c = 0;
        Set<Long> cleaned = new HashSet<>();
        cleaned.add(0L);
        for (char command : commands.toCharArray()) {
            if (command == 'F') {
                int nextRow = r + moves[direction][0], nextCol = c + moves[direction][1];
                if (nextRow >= 0 && nextRow < rows && nextCol >= 0 && nextCol < cols) {
                    r = nextRow;
                    c = nextCol;
                    cleaned.add(r * 1_000_000_007L + c);
                }
            } else {
                direction = (direction + (command == 'R' ? 1 : 3)) % 4;
            }
        }
        return cleaned.size();
    }
}
