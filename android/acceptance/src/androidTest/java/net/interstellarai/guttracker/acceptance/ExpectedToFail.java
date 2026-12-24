package net.interstellarai.guttracker.acceptance;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;
import org.junit.AssumptionViolatedException;
import org.junit.rules.TestRule;
import org.junit.runner.Description;
import org.junit.runners.model.Statement;

/**
 * Marks a scenario that is specified but not implemented. Its failed assertion is
 * reported as skipped. Once it passes, the test fails until the marker is removed.
 */
@Retention(RetentionPolicy.RUNTIME)
@Target(ElementType.METHOD)
@interface ExpectedToFail {
    /** What implements the scenario. */
    String until();

    class Rule implements TestRule {

        @Override
        public Statement apply(Statement test, Description description) {
            ExpectedToFail marker = description.getAnnotation(ExpectedToFail.class);
            if (marker == null) return test;
            return new Statement() {
                @Override
                public void evaluate() throws Throwable {
                    try {
                        test.evaluate();
                    } catch (AssertionError e) {
                        throw new AssumptionViolatedException("Expected to fail until " + marker.until(), e);
                    }
                    throw new AssertionError("The scenario passes: remove its @ExpectedToFail");
                }
            };
        }
    }
}
