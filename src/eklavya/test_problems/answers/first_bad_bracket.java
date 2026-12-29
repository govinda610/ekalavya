import java.util.*;

class Solution {
    public int solution(String line) {
        Deque<Integer> open = new ArrayDeque<>();
        for (int i = 0; i < line.length(); i++) {
            char c = line.charAt(i);
            if ("([{".indexOf(c) >= 0) {
                open.push(i);
            } else if (")]}".indexOf(c) >= 0) {
                if (open.isEmpty() || line.charAt(open.peek()) != "([{".charAt(")]}".indexOf(c))) {
                    return i;
                }
                open.pop();
            }
        }
        return open.isEmpty() ? -1 : open.peek();
    }
}
