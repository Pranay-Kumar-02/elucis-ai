import { createContext, useContext } from "react";

/** Opens the evidence drawer for a record from anywhere on the Insights page. */
export const OpenRecordContext = createContext<(recordId: string) => void>(() => undefined);
export const useOpenRecord = () => useContext(OpenRecordContext);
