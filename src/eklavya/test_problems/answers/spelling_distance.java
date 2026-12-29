import java.util.*;

class Solution {
    public int solution(String typed, String meant) {
        int n = typed.length(), m = meant.length();
        int[][] best = new int[n + 1][m + 1];
        for (int i = 0; i <= n; i++) {
            best[i][0] = i;
        }
        for (int j = 0; j <= m; j++) {
            best[0][j] = j;
        }
        for (int i = 1; i <= n; i++) {
            for (int j = 1; j <= m; j++) {
                char a = typed.charAt(i - 1), b = meant.charAt(j - 1);
                best[i][j] = a == b ? best[i - 1][j - 1]
                        : 1 + Math.min(best[i - 1][j - 1], Math.min(best[i - 1][j], best[i][j - 1]));
                if (i > 1 && j > 1 && a == meant.charAt(j - 2) && typed.charAt(i - 2) == b) {
                    best[i][j] = Math.min(best[i][j], best[i - 2][j - 2] + 1);
                }
            }
        }
        return best[n][m];
    }
}
