import java.util.*;

class Solution {
    public int[] solution(int[] a, int[] b) {
        List<Integer> out = new ArrayList<>();
        int i = 0, j = 0;
        while (i < a.length && j < b.length) {
            if (a[i] < b[j]) {
                out.add(a[i]);
                i++;
            } else if (a[i] > b[j]) {
                out.add(b[j]);
                j++;
            } else {
                i++;
                j++;
            }
        }
        return out.stream().mapToInt(Integer::intValue).toArray();
    }
}
