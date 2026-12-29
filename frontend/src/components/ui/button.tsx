import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type * as React from "react";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md text-body font-medium whitespace-nowrap transition-[color,background-color,border-color,box-shadow] duration-150 outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring focus-visible:outline-solid disabled:pointer-events-none [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default:
          "bg-ink font-semibold text-background hover:bg-ink/85 disabled:bg-muted disabled:text-muted-foreground",
        // Gold is kept for signing in and for asking the Assistant.
        accent:
          "bg-accent font-semibold text-on-accent hover:bg-accent-hover disabled:bg-muted disabled:text-muted-foreground",
        destructive:
          "bg-destructive text-white hover:bg-destructive/90 disabled:bg-muted disabled:text-muted-foreground dark:bg-destructive/25 dark:text-ink dark:hover:bg-destructive/35",
        outline:
          "border border-hairline-strong bg-transparent text-ink hover:border-ink-3 hover:bg-surface-2 disabled:text-muted-foreground",
        secondary:
          "bg-secondary text-secondary-foreground hover:bg-secondary/70 disabled:text-muted-foreground",
        ghost: "hover:bg-hover hover:text-ink disabled:text-muted-foreground",
        link: "text-accent-text underline-offset-4 hover:underline disabled:text-muted-foreground",
      },
      size: {
        default: "h-10 px-4 py-2 has-[>svg]:px-3.5",
        sm: "h-8 gap-1.5 rounded-md px-3 has-[>svg]:px-2.5",
        lg: "h-12 rounded-md px-6 text-body has-[>svg]:px-5",
        icon: "size-10",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      data-slot="button"
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  );
}

export { Button, buttonVariants };
