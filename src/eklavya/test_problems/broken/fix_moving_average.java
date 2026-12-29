import java.util.*;

class Solution {
    public double[] solution(int[] values, int k) {
        double[] out = new double[values.length - k];
        for (int i = 0; i < values.length - k; i++) {
            int total = 0;
            for (int j = i; j < i + k; j++) {
                total += values[j];
            }
            out[i] = total / k;
        }
        return out;
    }
}
