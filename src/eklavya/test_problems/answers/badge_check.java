import java.util.*;

class Solution {
    public boolean solution(String code) {
        if (!code.matches("[A-Z]{2}[0-9]{6}")) {
            return false;
        }
        int sum = 0;
        for (int i = 2; i < 7; i++) {
            sum += code.charAt(i) - '0';
        }
        return sum % 10 == code.charAt(7) - '0';
    }
}
