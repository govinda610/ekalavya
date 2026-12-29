import java.util.*;

class Solution {
    public String solution(String row, int[] groups) {
        for (int g : groups) {
            int at = row.indexOf(".".repeat(g));
            if (at >= 0) {
                row = row.substring(0, at) + "#".repeat(g) + row.substring(at + g);
            }
        }
        return row;
    }
}
