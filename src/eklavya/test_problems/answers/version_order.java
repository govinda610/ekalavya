import java.util.*;

class Solution {
    public String[] solution(String[] versions) {
        Map<String, int[]> keys = new HashMap<>();
        for (String version : versions) {
            keys.put(version, key(version));
        }
        String[] sorted = versions.clone();
        // sorting objects is stable, so equal versions keep their order
        Arrays.sort(sorted, (a, b) -> Arrays.compare(keys.get(a), keys.get(b)));
        return sorted;
    }

    // the numbers without the zeros at the end, so that 1.0 and 1 are equal
    private int[] key(String version) {
        int[] numbers = Arrays.stream(version.split("\\.")).mapToInt(Integer::parseInt).toArray();
        int length = numbers.length;
        while (length > 0 && numbers[length - 1] == 0) {
            length--;
        }
        return Arrays.copyOf(numbers, length);
    }
}
