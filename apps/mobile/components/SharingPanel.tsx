import { ApiError, listSharing, setSharing, type LenderLink } from "@fivo/api";
import { useEffect, useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Button, Meta, Panel, PanelHeader, Row } from "@/components/ui";
import { spacing, useTheme, type ColorPalette } from "@/lib/theme";

/**
 * Lenders that asked to see — or see — your weekly totals; mirrors the
 * web's SharingSection. Hidden when no lender has asked.
 */
export function SharingPanel() {
  const { colors } = useTheme();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [links, setLinks] = useState<LenderLink[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listSharing()
      .then(setLinks)
      .catch(() => setLinks([]));
  }, []);

  if (!links || links.length === 0) return null;

  async function choose(link: LenderLink, share: boolean) {
    setError(null);
    try {
      setLinks(await setSharing(link.id, share));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update sharing");
    }
  }

  return (
    <Panel testID="settings-sharing">
      <PanelHeader
        title="Sharing with lenders"
        subtitle="They see weekly money in and out, check-ins and your EMIs — never what you bought."
      />
      {links.map((link, i) => (
        <Row key={link.id} first={i === 0}>
          <View style={styles.main}>
            <Text style={styles.title}>{link.lender}</Text>
            <Meta>
              {link.status === "invited"
                ? "Asked to see your weekly totals"
                : link.status === "active"
                  ? "Sharing weekly totals"
                  : "Not sharing"}
            </Meta>
          </View>
          {link.status === "active" ? (
            <Button title="Stop" size="sm" onPress={() => choose(link, false)} testID="sharing-stop" />
          ) : (
            <Button
              title="Share"
              size="sm"
              variant="primary"
              onPress={() => choose(link, true)}
              testID="sharing-accept"
            />
          )}
        </Row>
      ))}
      {error ? <Text style={styles.error}>{error}</Text> : null}
    </Panel>
  );
}

const makeStyles = (colors: ColorPalette) =>
  StyleSheet.create({
    main: { flex: 1, minWidth: 0, gap: 2 },
    title: { fontSize: 15, fontWeight: "500", color: colors.onSurface },
    error: { color: colors.error, fontSize: 13, padding: spacing.lg },
  });
