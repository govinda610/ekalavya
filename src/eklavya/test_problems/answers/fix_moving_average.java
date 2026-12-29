import java.util.*;

class Solution {
    public double[] solution(int[] values, int k) {
        double[] averages = new double[values.length - k + 1];
        long sum = 0;
        for (int i = 0; i < values.length; i++) {
            sum += values[i];
            if (i >= k) {
                sum -= values[i - k];
            }
            if (i >= k - 1) {
                averages[i - k + 1] = (double) sum / k;
            }
        }
        return averages;
    }
}
