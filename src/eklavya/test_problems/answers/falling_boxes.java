import java.util.*;

class Solution {
    public String[] solution(String[] room) {
        int rows = room.length, cols = room[0].length();
        char[][] out = new char[rows][cols];
        for (char[] row : out) {
            Arrays.fill(row, '.');
        }
        for (int c = 0; c < cols; c++) {
            int free = rows - 1;
            for (int r = rows - 1; r >= 0; r--) {
                char tile = room[r].charAt(c);
                if (tile == '#') {
                    out[r][c] = '#';
                    free = r - 1;
                } else if (tile == 'o') {
                    out[free--][c] = 'o';
                }
            }
        }
        String[] drawing = new String[rows];
        for (int r = 0; r < rows; r++) {
            drawing[r] = new String(out[r]);
        }
        return drawing;
    }
}
