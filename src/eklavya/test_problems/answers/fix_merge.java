import java.util.*;

class Solution {
    public int[] solution(int[] a, int[] b) {
        int[] out = new int[a.length + b.length];
        int size = 0, i = 0, j = 0;
        while (i < a.length || j < b.length) {
            int next = j == b.length || (i < a.length && a[i] <= b[j]) ? a[i++] : b[j++];
            if (size == 0 || out[size - 1] != next) {
                out[size++] = next;
            }
        }
        return Arrays.copyOf(out, size);
    }
}
