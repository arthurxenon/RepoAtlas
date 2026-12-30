import type { Foo } from './types';
export type { Foo } from './types';
import {
  type Foo as F, type Bar,
} from './types';
import { type Foo as Other, bar } from './mixed';
import type { Foo as Repeated } from './both';
import { bar as value } from './both';
