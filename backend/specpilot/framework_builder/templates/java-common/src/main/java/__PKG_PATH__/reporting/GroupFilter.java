package __PKG__.reporting;

import java.util.Arrays;
import java.util.List;
import org.testng.IAlterSuiteListener;
import org.testng.xml.XmlSuite;
import org.testng.xml.XmlTest;

/**
 * Runs one suite by tag: mvn test -Dgroups=smoke (or regression, or smoke,regression).
 * Tags are TestNG groups on each test. Registered in testng.xml.
 */
public class GroupFilter implements IAlterSuiteListener {

    @Override
    public void alter(List<XmlSuite> suites) {
        String groups = System.getProperty("groups", "").trim();
        if (groups.isEmpty()) {
            return;
        }
        List<String> wanted = Arrays.stream(groups.split(",")).map(String::trim).filter(g -> !g.isEmpty()).toList();
        for (XmlSuite suite : suites) {
            for (XmlTest test : suite.getTests()) {
                wanted.forEach(test::addIncludedGroup);
            }
        }
    }
}
