import java.util.*;

class Solution {
    public double solution(int[] truth, int[] predicted) {
        int[] real = new int[5001];
        int[] said = new int[5001];
        int[] hits = new int[5001];
        for (int i = 0; i < truth.length; i++) {
            real[truth[i]]++;
            said[predicted[i]]++;
            if (truth[i] == predicted[i]) {
                hits[truth[i]]++;
            }
        }
        double sum = 0;
        int classes = 0;
        for (int c = 0; c <= 5000; c++) {
            if (real[c] + said[c] > 0) {
                sum += 2.0 * hits[c] / (real[c] + said[c]);
                classes++;
            }
        }
        return sum / classes;
    }
}
