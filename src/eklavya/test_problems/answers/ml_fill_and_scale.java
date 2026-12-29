import java.util.*;

class Solution {
    public double[] solution(String[] column) {
        int n = column.length;
        double[] values = new double[n];
        double[] known = new double[n];
        int count = 0;
        for (int i = 0; i < n; i++) {
            if (!column[i].equals("?")) {
                values[i] = Double.parseDouble(column[i]);
                known[count++] = values[i];
            }
        }
        Arrays.sort(known, 0, count);
        double median = (known[(count - 1) / 2] + known[count / 2]) / 2;

        double sum = 0;
        for (int i = 0; i < n; i++) {
            if (column[i].equals("?")) {
                values[i] = median;
            }
            sum += values[i];
        }
        double mean = sum / n;
        double squares = 0;
        for (double v : values) {
            squares += (v - mean) * (v - mean);
        }
        double deviation = Math.sqrt(squares / n);
        for (int i = 0; i < n; i++) {
            values[i] = deviation < 1e-12 ? 0 : (values[i] - mean) / deviation;
        }
        return values;
    }
}
