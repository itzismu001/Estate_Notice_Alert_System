"""EstateGuard controlled test email templates."""

from html import escape


def build_test_email(alert):

    disclaimer = (
        "SYNTHETIC TEST DATA — This message is for "
        "integration testing only. No legal action is required."
    )

    message = (
        "PROPERTY DETAILS\n"
        "Property reference: TEST-001\n"
        "Project: EstateGuard Demonstration Project\n"
        "Location: Fictional Test Village\n\n"
        "MATCHED IDENTIFIERS\n"
        "Survey number: TEST-123\n\n"
        "PUBLICATION DETAILS\n"
        "Newspaper: EstateGuard Test Daily\n"
        "Publication date: 28 December 2026\n"
        "Page: 1\n"
        "Notice type: Synthetic public notice\n\n"
        "VERIFICATION STATUS\n"
        "Controlled integration demonstration\n"
        f"Test alert reference: {getattr(alert, 'pk', 'DEMO')}\n\n"
        "No actual property or legal notice is involved."
    )

    return {
        "subject": "[TEST] EstateGuard | Property Notice Alert",
        "text": f"{disclaimer}\n\n{message}",
        "html": f"""
        <div style="background:#f1f5f9;padding:24px;
                    font-family:Arial,sans-serif">
          <div style="max-width:640px;margin:auto;
                      background:white;border-radius:10px;
                      overflow:hidden">
            <div style="background:#14283f;color:white;
                        padding:24px">
              <h1>EstateGuard</h1>
              <p>Intelligent Property Protection</p>
            </div>
            <div style="padding:24px;color:#334155">
              <div style="background:#fef3c7;padding:15px;
                          color:#92400e">
                {escape(disclaimer)}
              </div>
              <h2>Property Notice Alert</h2>
              <div style="white-space:pre-wrap;
                          line-height:1.7">
{escape(message)}
              </div>
            </div>
            <div style="background:#14283f;color:white;
                        padding:18px;text-align:center">
              EstateGuard | Property Monitoring System
            </div>
          </div>
        </div>
        """,
    }
